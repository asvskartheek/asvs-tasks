import { chromium } from "playwright"
import assert from "node:assert/strict"
const browser = await chromium.launch({ channel: "chrome", headless: true })
try {
  const page = await browser.newPage()
  page.on("pageerror", (err) => console.error(err.message))
  page.on("console", (msg) => {
    if (msg.type() === "error") console.error(msg.text())
  })
  await page.goto("http://127.0.0.1:4817")
  await page.waitForSelector("h1", { timeout: 4000 })
  console.log((await page.locator("body").innerText()).slice(0, 350))
  if (await page.locator("video").count()) {
    assert(await page.getByText("Approve selected").isDisabled())
    await page.locator("input").first().check()
    assert(await page.getByText("Approve selected").isEnabled())
    await page.locator("video").evaluate((v) => (v.currentTime = 17))
    await page.getByText("Mark time").click()
    await page.getByText("0:17").waitFor({ timeout: 2500 })
    await page.setViewportSize({ width: 390, height: 844 })
    assert(await page.evaluate(() => document.body.scrollWidth <= innerWidth))
  }
} finally {
  await browser.close()
}
