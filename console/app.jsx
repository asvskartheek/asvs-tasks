import React, { useRef, useState } from "react"
import { createRoot } from "react-dom/client"
import { A2uiSurface, createComponentImplementation } from "@a2ui/react"
import { Catalog, MessageProcessor } from "@a2ui/web_core"
import { CommonSchemas } from "@a2ui/web_core/v1_0"
import { z } from "zod"

const clock = (s) =>
  Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0")
const show = (value) => {
  try {
    return JSON.stringify(JSON.parse(value), null, 2)
  } catch {
    return value
  }
}
function Run({ title, status, elapsed, remaining, rows }) {
  return (
    <section>
      <header>
        <strong>Task Console</strong>
        <span>
          {status} · {clock(elapsed)} elapsed{" "}
          {remaining != null &&
            (remaining
              ? " · ~" + clock(remaining) + " left"
              : " · estimate exceeded")}
        </span>
      </header>
      <h1>{title}</h1>
      <div className="stepsGrid">
        {rows.map((r) => (
          <details key={r.name}>
            <summary>
              <b>{r.name}</b>
              <span data-status={r.status}>{r.status}</span>
              <small>
                {r.status === "queued"
                  ? "Queued"
                  : r.elapsed < 0.01
                    ? "<0.01s"
                    : r.elapsed + "s"}{" "}
                {r.attempt > 1 && " · attempt " + r.attempt}
                {r.failures.length > 0 &&
                  " · " +
                    r.failures.length +
                    (r.failures.length === 1
                      ? " failed attempt"
                      : " failed attempts")}
              </small>
            </summary>
            <p>
              Estimate {r.estimate}s ({r.basis}){" "}
              {r.cpu != null && " · CPU " + r.cpu + "s"}{" "}
              {r.bytes && " · " + r.bytes.toLocaleString() + " bytes"}
            </p>
            <pre>{show(r.evidence)}</pre>
            {r.failures.length > 0 && (
              <>
                <b>Failed attempts</b>
                {r.failures.map((f, i) => (
                  <pre key={i}>{f}</pre>
                ))}
              </>
            )}
          </details>
        ))}
      </div>
      {status !== "passed" && (
        <section className="timeline">
          <h2>Elapsed / estimate</h2>
          {rows.map((r) => (
            <div className="timing" key={r.name}>
              <b>{r.name}</b>
              <meter
                aria-label={r.name + " seconds"}
                min={0}
                max={Math.max(0.01, r.estimate, r.elapsed)}
                value={r.elapsed}
              />
              <code>
                {r.elapsed.toFixed(1)} / {r.estimate}s
              </code>
            </div>
          ))}
          {rows
            .filter((r) =>
              ["failed", "timeout", "check_failed"].includes(r.status),
            )
            .map((r) => (
              <p role="alert" key={r.name}>
                {r.failures.at(-1)}
              </p>
            ))}
        </section>
      )}
    </section>
  )
}
function Review({ review }) {
  const video = useRef(null)
  const [targets, select] = useState([])
  const [note, edit] = useState("")
  const [at, mark] = useState(null)
  const [error, setError] = useState("")
  const [busy, lock] = useState(false)
  const { version, revision, manifest, decision, stale, criteria } = review
  async function submit(action) {
    lock(true)
    try {
      const r = await fetch("/decision", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          version,
          revision,
          targets,
          action,
          note,
          at: at ?? video.current.currentTime,
        }),
      })
      if (!r.ok) throw Error((await r.json()).error)
      setError("")
      edit("")
      select([])
      mark(null)
      await sync()
    } catch (e) {
      setError(e.message)
    } finally {
      lock(false)
    }
  }
  return (
    <article>
      <video
        controls
        playsInline
        ref={video}
        poster={"/cover/" + version}
        src={"/video/" + version}
      />
      <section>
        <header>
          <h2>Publication review</h2>
          <code>{manifest.sha256.slice(0, 12)}</code>
        </header>
        {stale && <p role="alert">Previous decision expired</p>}
        {decision && (
          <p role="status">
            {decision.action} {Object.keys(decision.targets).join(", ")} ·{" "}
            {clock(decision.at)} {decision.note} ·{" "}
            {new Date(decision.time * 1000).toLocaleString()}
          </p>
        )}
        {Object.entries(manifest.platforms).map(([k, p]) => (
          <div className="platform" key={k}>
            <label>
              <input
                type="checkbox"
                className="checkbox checkbox-sm"
                checked={targets.includes(k)}
                onChange={(e) =>
                  select(
                    e.target.checked
                      ? [...targets, k]
                      : targets.filter((t) => t !== k),
                  )
                }
              />
              <b>{k}</b> {p.account} · {p.visibility}
            </label>
            {p.title && <strong>{p.title}</strong>}
            <p>{p.caption}</p>
            {p.comment && (
              <p>
                <b>First comment</b> {p.comment}
              </p>
            )}
          </div>
        ))}
        <div className="controls">
          <button
            className="btn btn-sm"
            onClick={() => {
              video.current.pause()
              mark(video.current.currentTime)
            }}
          >
            {at == null ? "Mark time" : clock(at)}
          </button>
          <textarea
            className="textarea"
            placeholder="Revision request"
            aria-label="Revision request"
            value={note}
            onChange={(e) => edit(e.target.value)}
          />
        </div>
        <div className="controls">
          <button
            className="btn"
            disabled={busy}
            onClick={() => submit("reject")}
          >
            Reject
          </button>
          <button
            className="btn"
            disabled={busy || !note.trim()}
            onClick={() => submit("revise")}
          >
            Request changes
          </button>
          <button
            className="btn primary"
            disabled={busy || !targets.length || !!note.trim()}
            onClick={() => submit("approve")}
          >
            Approve selected
          </button>
        </div>
        {error && <p role="alert">{error}</p>}
        <details>
          <summary>Visual evidence</summary>
          {Object.entries(criteria).map(([k, c]) => (
            <p key={k}>
              <b>
                {k} {c.score}/4 · {c.at}s
              </b>{" "}
              {c.evidence}
            </p>
          ))}
        </details>
      </section>
    </article>
  )
}
const widget = (name, render) =>
  createComponentImplementation(
    { name, schema: z.object({ payload: CommonSchemas.DynamicString }) },
    ({ props }) => (props.payload ? render(JSON.parse(props.payload)) : null),
  )
const catalog = new Catalog(
  "https://asvs-tasks.invalid/catalog/task-v1.json",
  "1.0",
  [
    widget("Run", (data) => <Run {...data} />),
    widget("Review", (data) =>
      data ? <Review key={data.version} review={data} /> : null,
    ),
  ],
  [],
)
const processor = new MessageProcessor([catalog])
const root = createRoot(document.querySelector("main"))
let installed = false
async function sync() {
  try {
    const r = await fetch("/messages")
    if (!r.ok) throw Error("Offline")
    const messages = await r.json()
    processor.processMessages(
      installed ? messages.filter((m) => m.updateDataModel) : messages,
    )
    if (!installed) {
      root.render(
        [...processor.model.surfacesMap.values()].map((surface) => (
          <A2uiSurface key={surface.id} surface={surface} />
        )),
      )
      installed = true
    }
    document.body.classList.remove("offline")
  } catch (e) {
    console.error(e)
    document.body.classList.add("offline")
  }
}
async function poll() {
  await sync()
  setTimeout(poll, 2000)
}
poll()
