"""Local read-only MCP stdio server. Database selection belongs to the operator."""
import json
import re
import sys
from contextlib import closing

from .api import dispatch
from .store import connect, read_snapshot

TOOLS = {
    "search": ("Ranked BM25 passages with filing links", ["q"], ["ticker","start","end","form"]),
    "financials": ("Annual financials and sources for current issuer at filing cutoff", ["ticker","as_of"], []),
    "compare": ("Compare two accessions within one issuer", ["a","b"], []),
    "provenance": ("Primary filing metadata by accession", ["accession"], []),
}


def catalog():
    return [dict(name=name,description=desc,inputSchema=dict(type="object",required=required,
        additionalProperties=False,properties={k:dict(type="string",minLength=1,maxLength=256)
        for k in required+optional})) for name,(desc,required,optional) in TOOLS.items()]


def call(db,name,args):
    _,required,optional=TOOLS[name]
    if not isinstance(args,dict) or set(required)-args.keys() or args.keys()-set(required+optional):
        raise ValueError
    for key,value in args.items():
        if not isinstance(value,str) or not value.strip() or len(value)>256:
            raise ValueError
        if key=="ticker" and not re.fullmatch(r"[A-Za-z0-9.-]{1,16}",value):
            raise ValueError
        if key in ("a","b","accession") and not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}",value):
            raise ValueError
    params=args.copy()
    path="/"+name
    if name=="financials":
        path="/companies/"+params.pop("ticker")+"/financials"
    elif name=="provenance":
        path="/filings/"+params.pop("accession")
    elif name=="search":
        params.update(mode="ranked",limit="5")
    with read_snapshot(db):
        data=json.dumps(dispatch(db,path,params),allow_nan=False)
    if len(data)>262144:
        raise ValueError
    return {"content":[{"type":"text","text":data}]}


def handle(db,request):
    if not isinstance(request,dict) or request.get("jsonrpc")!="2.0":
        return dict(jsonrpc="2.0",id=None,error=dict(code=-32600,message="Invalid request"))
    if "id" not in request:
        return None
    reply=dict(jsonrpc="2.0",id=request["id"])
    method=request.get("method")
    if method=="initialize":
        reply["result"]=dict(protocolVersion="2025-06-18",capabilities={"tools":{}},
                             serverInfo=dict(name="edgardb",version="1.0.0rc2"))
    elif method=="ping":
        reply["result"]={}
    elif method=="tools/list":
        reply["result"]={"tools":catalog()}
    elif method=="tools/call":
        try:
            p=request["params"]
            reply["result"]=call(db,p["name"],p["arguments"])
        except (ValueError,LookupError,TypeError):
            reply["error"]=dict(code=-32602,message="Invalid, missing or oversized research request")
    else:
        reply["error"]=dict(code=-32601,message="Unknown method")
    return reply


def main():
    with closing(connect(readonly=True)) as db:
        while line:=sys.stdin.buffer.readline(16385):
            if len(line)>16384:
                return
            try:
                result=handle(db,json.loads(line))
                if result is not None:
                    print(json.dumps(result),flush=True)
            except (ValueError,RecursionError):
                print('{"jsonrpc":"2.0","id":null,"error":{"code":-32700,"message":"Parse error"}}',flush=True)


if __name__=="__main__":
    main()
