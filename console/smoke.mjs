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
  if (await page.locator(".currentWork").count()) {
    assert.equal(
      await page.locator(".lifecycle:visible,.taskgraph:visible").count(),
      0,
    )
    await page.locator(".previous > summary").click()
  }
  const graph = page.locator(".taskgraph")
  if (await graph.count()) {
    const task = (name) => graph.getByRole("button", { name })
    if (await task(/^Review\b/).count()) {
      await task(/^Review\b/).click()
      await task(/^Visual review/).click()
      assert.match(
        await graph.locator(":scope > header").innerText(),
        /Review \/ Visual review/,
      )
      assert(await graph.locator(".level1 path").count())
      await task(/^Owner review/).click()
      assert.match(
        await graph.locator(":scope > header").innerText(),
        /Owner review/,
      )
    }
  }
  if (!(await page.locator(".currentWork").count())) {
    const bar = page.getByRole("progressbar")
    const value = Number(await bar.getAttribute("aria-valuenow"))
    assert(value >= 0 && value <= 100)
    const ledger = page.locator(".ledger summary")
    assert.match(await ledger.innerText(), /Wait ·/)
  }
  const old = await page.locator(".elapsed").last().innerText()
  if (
    !["Published", "Rejected", "Session ended"].includes(
      await page
        .locator("nav em, .portfolio a[aria-current] small")
        .first()
        .innerText(),
    )
  ) {
    await page.waitForFunction(
      (old) =>
        [...document.querySelectorAll(".elapsed")].at(-1).innerText !== old,
      old,
      { timeout: 3500 },
    )
  }
  assert(await page.locator(".bars button").count())
  assert.equal(await page.locator(".legend i").count(), 5)
  assert((await page.locator(".tick").count()) >= 2)
  assert(
    await page
      .locator(".bars button")
      .evaluateAll((buttons) =>
        buttons.every(
          (b) =>
            [...b.children].reduce(
              (v, i) => v + parseFloat(i.style.height),
              0,
            ) <= 100.001,
        ),
      ),
  )
  assert(
    await page
      .locator(".bars i")
      .first()
      .evaluate((e) => e.clientWidth > 0),
  )
  await page.locator(".bars button").last().click()
  await page.locator('select[aria-label="Iteration"]').selectOption("0")
  await page.setViewportSize({ width: 390, height: 844 })
  for (const button of await page
    .locator('.checkhead [data-slot="toggle-group-item"]')
    .all()) {
    await button.click()
    assert(await page.evaluate(() => document.body.scrollWidth <= innerWidth))
    const rows = page.locator(".rows button")
    if (await rows.count()) {
      if (
        (await button.innerText()).includes("D1") &&
        (await page.locator(".workbench .batch").count())
      ) {
        const slider = page.locator(".workbench .batch input").first()
        await page.locator(".workbench .batch summary").first().click()
        await slider.press("ArrowRight")
        assert(
          (
            await page.locator(".workbench .batch details").first().innerText()
          ).includes("Would"),
        )
      }
      await rows.last().click()
      if ((await button.innerText()).includes("D1")) {
        await page.waitForResponse((r) => r.url().endsWith("/messages"))
      }
      assert.equal(await rows.last().getAttribute("aria-pressed"), "true")
      assert.equal(
        await rows.last().locator("b").innerText(),
        await page.locator(".workbench h2").innerText(),
      )
    }
  }
  await page.setViewportSize({ width: 1280, height: 850 })
  await page
    .locator('.checkhead [data-slot="toggle-group-item"]')
    .first()
    .click()
  assert.equal(
    await page.locator(".lifecycle li").count(),
    (await page.locator(".currentWork").count()) ? 0 : 5,
  )
  if (
    (await page.locator("video").count()) &&
    (await page.getByText("Approve selected").count())
  ) {
    assert(await page.getByText("Approve selected").isDisabled())
    await page.locator("article input[type=checkbox]").first().check()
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
  const failed = run.attempts.find(
    (a) =>
      a.failure?.method === "Agent" &&
      a.stages.some((s) =>
        s.observations?.some(
          (o) => o.method === "Agent" && o.seconds > 0 && o.scores,
        ),
      ),
  )
  if (failed) {
    await page.locator(".legend button").last().click()
    const bar = page.locator(
      '.bars button[data-number="' + failed.iteration + '"]',
    )
    assert.match(await bar.getAttribute("title"), /Agent failed/)
    assert(await bar.locator('[data-stage="Agent"]').count())
    await bar.click()
    assert.match(await page.locator(".failedRun").innerText(), /Agent failed/)
  }
  if (run.revisions.at(-1)?.baseline) {
    await page
      .locator(".learning > summary")
      .filter({ hasText: "Feedback checks" })
      .click()
    assert.match(
      await page
        .locator(".learning")
        .filter({ hasText: "Feedback checks" })
        .innerText(),
      /Rejected vs/,
    )
  }
  const attempt = run.attempts.at(-1)
  const step = attempt.stages.at(-1)
  if (step?.boundary && attempt.end) {
    const replay = await browser.newPage()
    const frozen = attempt.end - step.boundary
    run.task.active -= frozen
    delete run.task.recordedState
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
    const complete = await replay
      .locator(".bars i")
      .first()
      .getAttribute("data-state")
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
        await replay.locator(".bars i").first().getAttribute("data-state"),
        complete,
      )
    await replay.close()
  }
} finally {
  await browser.close()
}
