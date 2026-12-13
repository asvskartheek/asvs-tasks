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
  const bar = page.getByRole("progressbar")
  const value = Number(await bar.getAttribute("aria-valuenow"))
  assert(value >= 0 && value <= 100)
  if (await page.locator("nav em.live").count()) {
    const start = await page.locator(".metrics strong").nth(1).innerText()
    await page.waitForFunction(
      (old) =>
        document.querySelectorAll(".metrics strong")[1].innerText !== old ||
        !document.querySelector("nav em.live"),
      start,
      { timeout: 4000 },
    )
    assert((await page.locator(".scale").innerText()).includes("IST"))
  }
  if (await page.locator("video").count()) {
    assert(await page.getByText("Approve selected").isDisabled())
    await page.locator("input").first().check()
    assert(await page.getByText("Approve selected").isEnabled())
    await page.locator("video").evaluate(async (v) => {
      v.muted = true
      await v.play()
    })
    await page.waitForFunction(
      () => document.querySelector("video").currentTime > 0.1,
      null,
      { timeout: 4000 },
    )
    await page.locator("video").evaluate((v) => {
      v.pause()
      v.currentTime = 17
    })
    await page.getByText("Mark time").click()
    await page
      .locator("button")
      .filter({ hasText: /^0:17$/ })
      .waitFor({ timeout: 2500 })
    await page.setViewportSize({ width: 390, height: 844 })
    assert(await page.evaluate(() => document.body.scrollWidth <= innerWidth))
  }
} finally {
  await browser.close()
}
