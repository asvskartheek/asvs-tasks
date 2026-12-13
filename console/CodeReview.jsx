import React, { useRef, useState, useEffect } from "react"
import { FileCode2, MessageSquare, X } from "lucide-react"

function range(a) {
  return a.start === a.end ? "L" + a.start : "L" + a.start + "–" + a.end
}

export default function CodeReview({
  sources = [],
  anchor,
  onAnchor,
  notes = [],
}) {
  const [choice, select] = useState(anchor?.kind === "code" ? anchor.name : "")
  const [cursor, move] = useState(1)
  const list = useRef(null)
  const base = useRef(0)
  const drag = useRef(false)
  const file = sources.find((f) => f.name === choice) || sources[0]
  const same = (a) =>
    a?.kind === "code" && a.name === file?.name && a.hash === file?.hash
  const selected = same(anchor) ? anchor : null
  useEffect(() => {
    base.current = 0
    drag.current = false
    move(1)
    if (list.current) list.current.scrollTop = 0
  }, [file?.hash, file?.name])
  if (!file) return null
  const prior = notes.filter((n) => same(n.anchor))
  const marked = new Set(prior.map((n) => n.anchor.start))

  function focusLine(i) {
    const row = list.current.querySelector('[data-line="' + i + '"]')
    if (row) {
      row.focus({ preventScroll: true })
      row.scrollIntoView({ block: "nearest", inline: "nearest" })
    }
    move(i)
  }

  function choose(i, extend = false) {
    if (!extend || !base.current) base.current = i
    move(i)
    onAnchor({
      kind: "code",
      name: file.name,
      hash: file.hash,
      start: Math.min(base.current, i),
      end: Math.max(base.current, i),
    })
  }
  function key(e, i) {
    const target = {
      ArrowDown: i + 1,
      ArrowUp: i - 1,
      Home: 1,
      End: file.lines.length,
    }[e.key]
    if (!target) return
    e.preventDefault()
    const next = Math.max(1, Math.min(file.lines.length, target))
    if (e.shiftKey) {
      if (!selected) base.current = i
      choose(next, true)
    } else base.current = 0
    focusLine(next)
  }

  return (
    <section className="codeReview" aria-label="Source review">
      <div className="sourceHead">
        <FileCode2 size={16} />
        <select
          aria-label="Source file"
          value={file.name}
          onChange={(e) => {
            select(e.target.value)
            onAnchor(null)
          }}
        >
          {sources.map((f) => (
            <option key={f.name} value={f.name}>
              {f.name}
            </option>
          ))}
        </select>
        {selected ? (
          <button
            type="button"
            aria-label="Clear code selection"
            onClick={() => {
              base.current = 0
              onAnchor(null)
            }}
          >
            {range(selected)} <X size={13} />
          </button>
        ) : (
          <small>{file.lines.length} lines</small>
        )}
      </div>
      <div
        className="sourceLines"
        ref={list}
        role="group"
        aria-label={file.name}
        onPointerUp={() => {
          drag.current = false
        }}
        onPointerCancel={() => {
          drag.current = false
        }}
      >
        {file.lines.map((line, index) => {
          const n = index + 1
          return (
            <button
              type="button"
              key={n}
              data-line={n}
              tabIndex={n === cursor ? 0 : -1}
              aria-label={"Line " + n + " " + line}
              aria-pressed={Boolean(
                selected && n >= selected.start && n <= selected.end,
              )}
              onKeyDown={(e) => key(e, n)}
              onFocus={() => move(n)}
              onPointerDown={(e) => {
                if (e.pointerType === "mouse" && e.button === 0) {
                  drag.current = true
                  choose(n, e.shiftKey)
                }
              }}
              onPointerEnter={(e) => {
                if (drag.current && e.buttons === 1) choose(n, true)
              }}
              onClick={(e) => {
                if (e.detail === 0 || e.nativeEvent.pointerType !== "mouse")
                  choose(n, e.shiftKey)
              }}
            >
              <span>
                {marked.has(n) && <MessageSquare size={10} />} {n}
              </span>
              <code>{line || " "}</code>
            </button>
          )
        })}
      </div>
      {prior.length > 0 && (
        <div className="sourceNotes">
          {prior.map((n) => (
            <button
              type="button"
              key={n.id}
              onClick={() => {
                base.current = n.anchor.start
                onAnchor(n.anchor)
                focusLine(n.anchor.start)
              }}
            >
              <b>{range(n.anchor)}</b> {n.text}
            </button>
          ))}
        </div>
      )}
    </section>
  )
}
