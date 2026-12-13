import { chromium } from "playwright"
import assert from "node:assert/strict"
const url = "http://127.0.0.1:4817"
const browser = await chromium.launch({ channel: "chrome" })
try {
  const page = await browser.newPage()
  const errors = []
  page.on("pageerror", (e) => errors.push(e.message))
  await page.goto(url)
  await page.waitForSelector(".portfolio a")
  const cards = page.locator(".portfolio a")
  const count = await cards.count()
  assert(count >= 2)
  for (let i = 0; i < count; i++) {
    const card = cards.nth(i)
    const href = await card.getAttribute("href")
    await card.click()
    await page
      .locator('.portfolio a[aria-current][href="' + href + '"]')
      .waitFor()
    const messages = await (
      await page.request.get(url + "/messages?" + href.slice(1))
    ).json()
    const payload = JSON.parse(messages[2].updateDataModel.value.payload)
    assert.equal(
      await page.locator("h1").innerText(),
      payload.title ?? "Feed unavailable",
    )
    assert.equal(JSON.parse(messages[5].updateDataModel.value.payload), null)
    assert.equal(await page.locator("#checkpoint").count(), 0)
    if (payload.task) {
      if (payload.task.recordedState) {
        assert.equal(
          await page.locator(".lifecycle:visible,.taskgraph:visible").count(),
          0,
        )
        assert(await page.locator(".currentWork").isVisible())
        await page.locator(".previous > summary").click()
      }
      const definition = page.locator(".definition")
      assert((await definition.innerText()).includes("Instance"))
      assert((await definition.innerText()).includes(payload.instanceKey))
      await definition.locator(":scope > summary").click()
      const latest = payload.policies.at(-1).policy
      if (latest) {
        assert.equal(
          await definition.locator(".ruleline").count(),
          latest.base.checks.length + latest.local.length,
        )
        assert(
          (await definition.innerText()).includes(latest.version.slice(0, 8)),
        )
      } else
        assert((await definition.innerText()).includes("Version unrecorded"))
      await page.setViewportSize({ width: 390, height: 844 })
      assert(await page.evaluate(() => document.body.scrollWidth <= innerWidth))
      await page.setViewportSize({ width: 1280, height: 800 })
      for (const r of payload.rows)
        assert(
          (await page.locator(".taskgraph").innerText()).includes(
            payload.graph.find((x) => x.id === r.name)?.label ?? r.name,
          ) || payload.rows.some((x) => x.name === "visual-review"),
        )
    }
    if (payload.inbox?.media) {
      if (!(await page.locator(".compose[open]").count()))
        await page.locator(".compose > summary").click()
      const player = page.locator(".compose video")
      await player.evaluate((v) => {
        v.preload = "metadata"
        v.load()
      })
      await page.waitForFunction(
        () => document.querySelector(".compose video").duration > 1,
        null,
        { timeout: 5000 },
      )
      await player.evaluate((v) => (v.currentTime = 1))
      await page.locator(".pinTime").click()
      assert.match(await page.locator(".compose").innerText(), /0:01/)
      await page
        .getByLabel("Task feedback")
        .fill("Draft in isolated test browser")
      assert(await page.locator(".compose button[type=submit]").isEnabled())
    }
    console.log(payload.title, payload.task?.state)
  }
  await page.setViewportSize({ width: 390, height: 844 })
  assert(await page.evaluate(() => document.body.scrollWidth <= innerWidth))
  await page.goBack()
  await page.waitForFunction(
    () =>
      document.querySelector(".portfolio a[aria-current]").hash ===
      location.hash,
  )
  assert.equal(
    (await page.request.get(url + "/messages?task=../bogus")).status(),
    404,
  )
  assert.equal(
    (
      await page.request.post(url + "/decision", {
        data: {},
        headers: { Origin: url },
      })
    ).status(),
    403,
  )
  assert.deepEqual(errors, [])
} finally {
  await browser.close()
}
