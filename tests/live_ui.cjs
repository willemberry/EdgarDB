// Offline DOM smoke with genuine data. Requires a locally captured SEC database.
const assert=require("node:assert/strict")
const {JSDOM}=require("jsdom")
const {execFileSync}=require("node:child_process")
const fs=require("node:fs")
if (!process.env.EDGAR_DB) throw new Error("Set EDGAR_DB to a genuine local corpus")
const read=file=>fs.readFileSync("edgardb/static/"+file,"utf8")
const dom=new JSDOM(read("index.html"),{url:"http://localhost/#company?ticker=AAPL",runScripts:"outside-only"})
const w=dom.window,d=w.document
w.scrollTo=()=>{}
w.HTMLElement.prototype.scrollIntoView=()=>{}
w.fetch=async route=>{
  const u=new URL(route,w.location.href)
  assert.equal(u.origin,w.location.origin)
  const script="import json,sys;from edgardb.api import response;c,_,b=response(*sys.argv[1:]);print(json.dumps([c,b.decode()]))"
  const [code,body]=JSON.parse(execFileSync(process.env.PYTHON||"python3",["-c",script,u.pathname,u.search.slice(1)],{encoding:"utf8",env:process.env,maxBuffer:32*1024*1024}))
  return {ok:code===200,json:()=>JSON.parse(body),text:()=>body}
}
const find=q=>d.querySelector(q)
const settle=async()=>{for(let i=0;i<100;i++){await new Promise(r=>setTimeout(r,20));if(find("main").getAttribute("aria-busy")==="false")return}throw new Error("View not ready")}
async function run(){
  w.eval(read("app.js")); await settle()
  assert.match(find(".numeric").textContent,/416,161/)
  assert.match(find("details a").href,/^https:\/\/www.sec.gov\//)
  assert.ok(!find("main").textContent.includes("Selected excerpts"))
  w.location.hash="search?q=supply%20chain&ticker=AAPL&form=10-K&mode=ranked"; await settle()
  assert.ok(find(".hit")&&find("mark"))
  w.location.hash=find(".hit").hash; await settle()
  assert.match(find("main a[target]").href,/^https:\/\/www.sec.gov\//)
  assert.ok(!find("main").textContent.includes("Selected excerpts"))
  w.location.hash="compare?ticker=AAPL"; await settle()
  assert.ok(find("ins")&&find("del"), find("main").textContent.slice(0,500))
  console.log("PASS genuine SEC financial history, ranked filtered search, highlights, reader, source links, comparison")
}
run().finally(()=>w.close()).catch(err=>{console.error(err);process.exitCode=1})
