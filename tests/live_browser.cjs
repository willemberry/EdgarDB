// Explicit opt-in UI checks against a genuine local SEC corpus (no external navigation).
const {chromium} = require("playwright")
const assert = require("node:assert/strict")
const base = process.env.EDGAR_URL
if (!base) throw new Error("Set EDGAR_URL to the local genuine corpus server")
;(async()=>{
  const browser = await chromium.launch(process.env.CHROMIUM_EXECUTABLE ? {executablePath:process.env.CHROMIUM_EXECUTABLE} : {})
  try {
    const page=await browser.newPage({viewport:{width:1200,height:800}})
    await page.route("**/*",route=>new URL(route.request().url()).origin===new URL(base).origin ? route.continue() : route.abort())
    const errors=[]
    page.on("pageerror",err=>errors.push(String(err)))
    await page.goto(base+"/#company?ticker=AAPL")
    await page.locator(".numeric").waitFor()
    assert.match(await page.locator(".numeric").innerText(),/416,161/)
    assert.match(await page.locator("details a").first().getAttribute("href"),/^https:\/\/www.sec.gov\//)
    assert.equal(await page.getByText("Selected excerpts", {exact:false}).count(),0)
    if(process.env.LIVE_SCREENSHOT) await page.screenshot({path:process.env.LIVE_SCREENSHOT,type:"jpeg",quality:65})
    await page.locator(".numeric details").first().evaluate(el=>el.open=true)
    await page.getByText("View revision history").first().click()
    await page.getByText("First seen (UTC)",{exact:true}).waitFor()
    assert.ok(await page.locator("tbody a").count())
    await page.goto(base+"/#search?q=supply%20chain&ticker=AAPL&form=10-K&mode=ranked")
    await page.locator(".hit").first().waitFor()
    assert.ok(await page.locator("mark").count())
    await page.locator(".hit").first().click()
    await page.getByText("Original SEC filing", {exact:false}).waitFor()
    assert.equal(await page.getByText("Selected excerpts", {exact:false}).count(),0)
    await page.goto(base+"/#compare?ticker=AAPL")
    await page.locator("ins").first().waitFor({timeout:15000})
    assert.deepEqual(errors,[])
    console.log("PASS actual SEC financial observations, source links, ranked search, highlights, filing reader, comparison")
  } finally { await browser.close() }
})().catch(err=>{console.error(err);process.exitCode=1})
