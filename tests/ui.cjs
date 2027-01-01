const assert = require("node:assert/strict")
const {JSDOM}=require("jsdom")
const {execFileSync}=require("node:child_process")
const fs=require("node:fs"), os=require("node:os"), path=require("node:path")
const tmp=fs.mkdtempSync(path.join(os.tmpdir(),"edgardb-"))
function python(...args){
  return execFileSync(process.env.PYTHON||"python3",args,{encoding:"utf8",env:{...process.env,EDGAR_DB:path.join(tmp,"demo.db")}})
}
python("-m","edgardb.cli","demo")
const read=file=>fs.readFileSync("edgardb/static/"+file,"utf8")
const dom=new JSDOM(read("index.html"),{url:"http://localhost/",runScripts:"outside-only"})
const w=dom.window,d=w.document
w.scrollTo=()=>{}
w.HTMLElement.prototype.scrollIntoView=()=>{}
w.fetch=async route=>{
  const u=new URL(route,w.location.href)
  const [code,body]=JSON.parse(python("-c","import json,sys;from edgardb.api import response;c,_,b=response(*sys.argv[1:]);print(json.dumps([c,b.decode()]))",u.pathname,u.search.slice(1)))
  return {ok:code===200,json:()=>JSON.parse(body),text:()=>body}
}
const find=q=>d.querySelector(q)
const settle=async()=>{await new Promise(r=>setTimeout(r,20));assert.equal(find("main").getAttribute("aria-busy"),"false")}
const shot=name=>{
  if(process.env.SNAPSHOT_DIR){
    const html=dom.serialize().replace(/<script.*?<\/script>/,"").replace(/<link rel="stylesheet"[^>]*>/,()=>"<style>"+read("style.css")+"</style>")
    fs.writeFileSync(path.join(process.env.SNAPSHOT_DIR,name+".html"),html)
  }
}
async function run(){
  w.eval(read("app.js"))
  await settle()
  assert.equal(d.querySelectorAll("tbody tr").length,11)
  shot("home")
  find("input[name=q]").value='"artificial intelligence"'
  find("form").dispatchEvent(new w.Event("submit",{bubbles:true,cancelable:true}))
  await settle()
  assert.equal(d.querySelectorAll(".hit").length,7)
  assert.ok(find("mark"))
  d.dispatchEvent(new w.KeyboardEvent("keydown",{key:"j"}))
  assert.equal(d.activeElement,find(".hit"))
  shot("search")
  w.location.hash=find(".hit").hash
  await settle()
  assert.ok(find("aside a"))
  assert.ok(find("main a[target]").href.startsWith("https://www.sec.gov/"))
  w.location.hash="company?ticker=AAPL"
  await settle()
  assert.equal(d.querySelectorAll(".plot").length,2)
  assert.match(find(".numeric").textContent,/416,161/)
  assert.match(find("[download]").href,/format=csv/)
  assert.ok(find("details a"))
  shot("company")
  w.location.hash="compare"
  await settle()
  assert.ok(find("ins")&&find("del"))
  assert.match(find(".numeric").textContent,/25,126/)
  shot("compare")
  find("#theme").click()
  assert.ok(d.documentElement.classList.contains("dark"))
  shot("dark")
  w.location.hash="developers"
  await settle()
  assert.match(find("pre").textContent,/passage_id/)
  w.location.hash="companies"
  await settle()
  assert.equal(d.querySelectorAll("tbody tr").length,10)
  python("-c", "from edgardb.store import connect,save; db=connect(); save(db,320193,'synthetic-ui','10-K','2025-01-01','','url',[('Risk','cyberrisk control')]*300); db.close()")
  w.location.hash="search?q=cyberrisk&mode=hybrid&ticker=AAPL"
  await settle()
  assert.match(find("main").textContent,/ranked candidate passages/)
  assert.match(find("main").textContent,/not an exhaustive corpus count/)
  w.location.hash="search?q=cyberrisk&mode=vector&ticker=AAPL"
  await settle()
  assert.match(find("main").textContent,/Partial index; run vector-sync/)
  python("-m","edgardb.cli","vector-sync")
  w.location.hash="search?q=cyberrisk%20control&mode=vector&ticker=AAPL"
  await settle()
  assert.match(find("main").textContent,/positive vector matches/)
  assert.ok(find(".hit"))
  w.location.hash="search?q=cyberrisk%20unseenword&mode=ranked&ticker=AAPL"
  await settle()
  assert.ok(find(".hit"))
  w.location.hash="search?q=%3Csvg%20onload%3Dalert%281%29%3E"
  await settle()
  assert.equal(find("main svg"),null)
  python("-c", "from edgardb.store import connect; db=connect(); db.execute(\"UPDATE filing SET url='javascript:alert(1)' WHERE id='synthetic-ui'\"); db.commit(); db.close()")
  w.location.hash="filing?id=synthetic-ui"
  await settle()
  assert.ok(!Array.from(d.querySelectorAll("main a")).some(a=>a.href.startsWith("javascript:")))
  assert.match(find("main").textContent,/source unavailable/)
  console.log("PASS overview, phrase search, keyboard, reader, financials, comparison, theme, API explorer, directory, escaping")
}
run().finally(()=>{w.close();fs.rmSync(tmp,{recursive:true})})
