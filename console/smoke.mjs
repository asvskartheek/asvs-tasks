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
  const ledger = page.locator(".ledger summary")
  assert.match(await ledger.innerText(), /Wait ·/)
  const old = await page.locator(".taskMetrics strong").last().innerText()
  if (
    !["Approved", "Rejected"].includes(await page.locator("nav em").innerText())
  ) {
    await page.waitForFunction(
      (old) =>
        [...document.querySelectorAll(".taskMetrics strong")].at(-1)
          .innerText !== old,
      old,
      { timeout: 3500 },
    )
  }
  const gates = page.locator(".gate")
  assert.equal(await gates.count(), 6)
  const counts = (await gates.locator("b").allTextContents()).map(Number)
  assert(counts.every((v, i) => !i || v <= counts[i - 1]))
  await gates.nth(2).click()
  assert.equal(await page.locator(".flow aside header b").innerText(), "Render")
  await page.locator('[data-slot="toggle-group-item"]').last().click()
  await page.setViewportSize({ width: 390, height: 844 })
  for (const button of await page.locator(".strip button").all()) {
    await button.click()
    assert(await page.evaluate(() => document.body.scrollWidth <= innerWidth))
    await button.click()
  }
  await page.locator(".history>summary").click()
  await page.locator(".history details summary").first().click()
  assert(await page.evaluate(() => document.body.scrollWidth <= innerWidth))
  await page.setViewportSize({ width: 1280, height: 850 })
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
  // Replay an observed boundary in an isolated browser. No decisions or jobs.
  const recorded = await (
    await page.request.get("http://127.0.0.1:4817/messages")
  ).json()
  const model = recorded[2].updateDataModel.value
  const run = JSON.parse(model.payload)
  const attempt = run.attempts.at(-1)
  const step = attempt.stages.at(-1)
  if (step?.boundary && attempt.end) {
    const replay = await browser.newPage()
    const frozen = attempt.end - step.boundary
    run.task.active -= frozen
    run.task.state = "Creating"
    run.status = attempt.status = "running"
    delete attempt.end
    step.status = "verifying"
    delete step.end
    delete step.check
    const row = run.rows.find((r) => r.name === step.name)
    row.status = "verifying"
    row.elapsed = step.boundary - step.start
    run.now = step.boundary
    run.elapsed = run.now - attempt.start
    run.remaining = 10
    run.revisions = []
    model.payload = JSON.stringify(run)
    recorded[5].updateDataModel.value.payload = "null"
    await replay.route("**/messages", (route) =>
      route.fulfill({ json: recorded }),
    )
    await replay.goto("http://127.0.0.1:4817")
    const timer = replay.locator(".ledger summary b").first()
    const initial = await timer.innerText()
    assert(initial.includes("Verify"))
    const complete = await replay.locator(".stage code").first().innerText()
    await replay.waitForFunction(
      (first) =>
        document
          .querySelector(".ledger summary b")
          .innerText.split("Verify ")[1] !== first,
      initial.split("Verify ")[1],
      { timeout: 1900 },
    )
    if (step.name !== run.rows[0].name)
      assert.equal(
        await replay.locator(".stage code").first().innerText(),
        complete,
      )
    await replay.close()
  }
} finally {
  await browser.close()
}
