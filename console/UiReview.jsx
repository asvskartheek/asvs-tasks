import React, { useEffect, useState } from "react"
import { createPortal } from "react-dom"
import { MapPin } from "lucide-react"

// Stable landmarks and data attributes first. Never copy text, input values,
// external links, or dynamic error messages into a pin.
const landmarks = {
  portfolio: "Task list",
  overview: "Progress",
  rail: "Progress bar",
  elapsed: "Elapsed time",
  eta: "ETA",
  taskgraph: "Task graph",
  graphrow: "Subtasks",
  nodebody: "Step details",
  definition: "Checks",
  ledger: "Time breakdown",
  lifecycle: "Lifecycle",
  bars: "Duration chart",
  legend: "Chart legend",
  times: "Stage times",
  workbench: "Verification",
  rows: "Check list",
  checkhead: "Check filters",
  learning: "Learning history",
  analysis: "Analysis",
  inbox: "Feedback",
  findings: "Open findings",
  previous: "Previous work",
  dashboard: "Dashboard",
}
function pathOf(element) {
  const path = []
  for (let el = element; el && el !== document.body; el = el.parentElement) {
    let part = el.localName
    const cls = [...el.classList].find((c) => /^[a-z][\w-]*$/i.test(c))
    if (cls) part += "." + cls
    const number = el.getAttribute("data-number")
    if (/^\d+$/.test(number)) part += '[data-number="' + number + '"]'
    const method = el.getAttribute("data-method")
    if (["Agent", "Code", "D1", "Human"].includes(method))
      part += '[data-method="' + method + '"]'
    const href = el.getAttribute("href")
    if (/^#task=[a-z0-9_-]{1,64}$/.test(href)) part += '[href="' + href + '"]'
    if (document.querySelectorAll(part).length === 1) {
      path.unshift(part)
      break
    }
    const peers = [...el.parentElement.children].filter((n) => n.matches(part))
    if (peers.length > 1)
      part += ":nth-child(" + (peers.indexOf(el) + 1) + " of " + part + ")"
    path.unshift(part)
  }
  return path.join(" > ")
}
function labelOf(el) {
  const tag = {
    button: "button",
    a: "link",
    select: "selector",
    summary: "section",
    textarea: "text box",
  }[el.localName]
  for (const [cls, label] of Object.entries(landmarks)) {
    if (el.closest("." + cls)) return tag ? label + " · " + tag : label
  }
  return "Page"
}
function resolve(pin) {
  try {
    const el = document.querySelector(pin.selector)
    if (el?.closest("main") && labelOf(el) === pin.label) return el
  } catch {
    /* A past version may use a different selector. */
  }
  return null
}
const point = (n) => Math.min(1, Math.max(0, n))
function hit(x, y) {
  const raw = document
    .elementsFromPoint(x, y)
    .find((n) => n.closest("main") && !n.closest(".ui-pin-tools"))
  if (!raw || raw.matches("main,a2ui-react-run,.dashboard")) return null
  const el =
    raw.closest("button,a,summary,input,textarea,select") ||
    raw.closest("svg") ||
    raw
  const rect = el.getBoundingClientRect()
  if (!rect.width || !rect.height) return null
  return {
    el,
    rect,
    x: point((x - rect.left) / rect.width),
    y: point((y - rect.top) / rect.height),
  }
}
function outline({ rect, x, y }, marker) {
  return (
    <>
      <div
        className="ui-pin-halo"
        style={{
          left: rect.left,
          top: rect.top,
          width: rect.width,
          height: rect.height,
        }}
      />
      {marker && (
        <div
          className="ui-pin-dot"
          style={{
            left: rect.left + rect.width * x,
            top: rect.top + rect.height * y,
          }}
        >
          {marker}
        </div>
      )}
    </>
  )
}
export default function UiReview({ anchor, onAnchor, notes = [] }) {
  const [placing, start] = useState(false)
  const [hover, highlight] = useState(null)
  const [visit, select] = useState(null)
  const [position, move] = useState(null)
  const [error, report] = useState("")
  const pins = notes.filter((n) => n.anchor?.kind === "ui")
  const current = anchor?.kind === "ui" ? anchor : null
  const pin = visit?.pin || current
  useEffect(() => {
    if (!placing && !visit) return
    const close = (e) => {
      if (e.key === "Escape") {
        e.preventDefault()
        start(false)
        highlight(null)
        select(null)
      }
    }
    window.addEventListener("keydown", close, true)
    return () => window.removeEventListener("keydown", close, true)
  }, [placing, visit])
  useEffect(() => {
    if (!pin || placing) {
      move(null)
      return
    }
    let frame
    const update = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        const rect = resolve(pin)?.getBoundingClientRect()
        move(rect?.width && rect.height ? { ...pin, rect } : null)
      })
    }
    update()
    const resize = new ResizeObserver(update)
    resize.observe(document.body)
    window.addEventListener("scroll", update, true)
    window.addEventListener("resize", update)
    return () => {
      cancelAnimationFrame(frame)
      resize.disconnect()
      window.removeEventListener("scroll", update, true)
      window.removeEventListener("resize", update)
    }
  }, [pin, placing])
  function place(event) {
    event.preventDefault()
    event.stopPropagation()
    const target = hit(event.clientX, event.clientY)
    if (!target) return
    const { el, x, y } = target
    start(false)
    highlight(null)
    onAnchor({
      kind: "ui",
      selector: pathOf(el),
      label: labelOf(el),
      x,
      y,
      width: innerWidth,
      height: innerHeight,
    })
  }
  function jump(item, index) {
    start(false)
    highlight(null)
    const el = resolve(item)
    if (!el) {
      report("This element is no longer on the page.")
      select(null)
      return
    }
    for (let n = el.parentElement; n; n = n.parentElement)
      if (n.tagName === "DETAILS") n.open = true
    el.scrollIntoView({ block: "center", inline: "center" })
    report("")
    select({ pin: item, index })
  }
  return (
    <div className="ui-pin-tools">
      <button
        type="button"
        aria-pressed={placing}
        onClick={() => {
          report("")
          select(null)
          start(true)
        }}
      >
        <MapPin size={15} />
        Pin on page
      </button>
      {current && (
        <button type="button" onClick={() => jump(current, "•")}>
          {current.label}
        </button>
      )}
      {pins.map((note, i) => (
        <button
          type="button"
          key={note.id}
          aria-label={"Show pin " + (i + 1) + " on " + note.anchor.label}
          onClick={() => jump(note.anchor, i + 1)}
        >
          {i + 1} · {note.anchor.label}
        </button>
      ))}
      {visit && (
        <button type="button" onClick={() => select(null)}>
          Hide pin
        </button>
      )}
      {error && <span role="status">{error}</span>}
      {createPortal(
        placing ? (
          <div
            className="ui-pin-layer"
            onClick={place}
            onPointerMove={(e) => highlight(hit(e.clientX, e.clientY))}
            onPointerLeave={() => highlight(null)}
          >
            {hover && outline(hover)}
            <button
              type="button"
              autoFocus
              onClick={(e) => {
                e.stopPropagation()
                start(false)
                highlight(null)
              }}
            >
              Cancel pin · Esc
            </button>
          </div>
        ) : position && pin ? (
          outline(position, visit?.index || "•")
        ) : null,
        document.body,
      )}
    </div>
  )
}
