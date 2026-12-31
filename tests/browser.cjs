const {chromium}=require("playwright")
const assert=require("node:assert/strict")
;(async()=>{
 const browser=await chromium.launch(process.env.CHROMIUM_EXECUTABLE ? {executablePath:process.env.CHROMIUM_EXECUTABLE} : {})
 try {
  for(const width of [390,1280]){
   const page=await browser.newPage({viewport:{width,height:900}})
   page.setDefaultTimeout(8000)
   const errors=[]
   page.on("pageerror",err=>errors.push(String(err)))
   await page.goto(process.env.EDGAR_URL||"http://127.0.0.1:8000")
   await page.getByRole("heading",{name:"Recently indexed"}).waitFor()
   await page.getByText("artificial intelligence",{exact:true}).click()
   await page.locator(".hit").first().click()
   await page.getByText("Original SEC filing",{exact:false}).waitFor()
   await page.locator("nav a[href='#compare']").click()
   await page.locator("ins").first().waitFor()
   await page.locator("#theme").click()
   await page.locator("html.dark").waitFor()
   await page.getByRole("link",{name:"Companies",exact:true}).click()
   await page.getByText("AAPL",{exact:true}).click()
   await page.locator(".plot").first().waitFor()
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
   assert.deepEqual(errors,[])
   await page.close()
  }
 } finally {await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1})
