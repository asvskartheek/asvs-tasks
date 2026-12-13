import { chromium } from "playwright"
import assert from "node:assert/strict"
const origin = process.env.CONSOLE_URL || "http://127.0.0.1:4817"
const b = await chromium.launch({ channel: "chrome" }),
  p = await b.newPage()
p.setDefaultTimeout(6000)
const sent = [],
  errors = []
p.on("pageerror", (e) => errors.push(e.message))
// No delivery during browser testing.
await p.route("**/feedback", (r) => {
  sent.push(r.request().postDataJSON())
  return r.fulfill({ json: { status: "Simulated" } })
})
try {
  let videos = 0
  for (const card of (await (await p.request.get(origin + "/messages")).json())
    .slice(2, 3)
    .map((m) => JSON.parse(m.updateDataModel.value.payload).board.cards)
    .flat()) {
    const payload = JSON.parse(
      (
        await (await p.request.get(origin + "/messages?task=" + card.id)).json()
      )[2].updateDataModel.value.payload,
    )
    if (!payload.inbox?.media) continue
    await p.goto(origin + "/live#task=" + card.id, {
      waitUntil: "domcontentloaded",
    })
    await p.waitForSelector(
      '.portfolio a[href="#task=' + card.id + '"][aria-current]',
    )
    await p.waitForSelector(".pinTime:enabled")
    const slider = p.getByLabel("Video second")
    await slider.press("Home")
    await slider.press("ArrowRight")
    await p.getByLabel("Forward one second").click()
    await p.locator(".pinTime").click()
    assert.equal(
      await p.locator(".compose form header b").innerText(),
      "At 0:02",
    )
    await p.getByLabel("Task feedback").fill("Isolated timeline test")
    await p.reload({ waitUntil: "domcontentloaded" })
    assert.equal(
      await p.locator(".compose form header b").innerText(),
      "At 0:02",
    )
    await p.getByRole("button", { name: "Add comment" }).click()
    await p.reload({ waitUntil: "domcontentloaded" })
    await p.waitForSelector(".pinTime:enabled")
    assert.match(await p.locator(".draftMoments").innerText(), /0:02/)
    await slider.press("Home")
    await slider.press("ArrowRight")
    await p.locator(".pinTime").click()
    await p.getByLabel("Task feedback").fill("Second isolated test")
    await p.locator(".compose button[type=submit]").click()
    await p.getByText("Simulated", { exact: true }).waitFor()
    assert.deepEqual(
      sent.at(-1).moments.map((m) => m.at),
      [2, 1],
    )
    assert.equal(sent.at(-1).task, card.id)
    assert.equal(sent.at(-1).token, payload.inbox.token)
    videos++
  }
  assert(videos > 0)
  console.log(
    videos,
    "live videos, seek, pin, reload and simulated send passed",
  )
  await p.goto(origin + "/live#task=console", { waitUntil: "domcontentloaded" })
  await p.getByRole("button", { name: "Code", exact: true }).first().click()
  await p.locator(".codeReview [data-line='2']").click()
  await p.locator(".codeReview [data-line='5']").click({ modifiers: ["Shift"] })
  assert.equal(await p.locator(".codeReview [aria-pressed=true]").count(), 4)
  await p.getByLabel("Task feedback").fill("Isolated line-range check")
  await p.reload({ waitUntil: "domcontentloaded" })
  await p.locator(".compose button[type=submit]").click()
  await p.getByText("Simulated", { exact: true }).waitFor()
  const code = sent.at(-1).anchor
  assert.equal(code.kind, "code")
  assert.deepEqual([code.start, code.end], [2, 5])
  console.log("Code selection and reload passed")
  await p.getByRole("button", { name: "Interface", exact: true }).click()
  const pin = p.getByRole("button", { name: "Pin on page" })
  await pin.click()
  await p.keyboard.press("Escape")
  assert.equal(await p.locator(".ui-pin-layer").count(), 0)
  const target = p.locator(".portfolio a").first()
  await pin.click()
  await p.locator(".ui-pin-layer").waitFor()
  await target.scrollIntoViewIfNeeded()
  const xy = await target.boundingBox()
  await p.mouse.click(xy.x + 25, xy.y + 25)
  await p.getByRole("button", { name: "Clear pin" }).waitFor()
  assert(p.url().endsWith("#task=console"))
  await p.getByLabel("Task feedback").fill("Isolated pin test")
  await p.locator(".compose button[type=submit]").click()
  await p.waitForFunction(
    () => !document.querySelector(".compose textarea").value,
  )
  assert.equal(sent.at(-1).anchor.kind, "ui")
  assert(sent.at(-1).anchor.selector.includes("a"))
  console.log("UI click intercepted, Escape and pin passed")
  assert.deepEqual(errors, [])
} finally {
  await b.close()
}
