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
const done = (s) => ["passed", "rechecked", "reused"].includes(s)
const active = (s) => ["running", "verifying"].includes(s)
const stamp = (s) =>
  new Date(s * 1000).toLocaleTimeString("en-GB", {
    timeZone: "Asia/Kolkata",
    hour12: false,
  })
const names = {
  script: "Script",
  voice: "Narration",
  render: "Render",
  "visual-review": "Visual review",
}
const colors = ["#8899bc", "#36afad", "#5262ec", "#c085f0"]
function Run({
  title,
  status,
  elapsed,
  remaining,
  rows,
  attempts = [],
  started,
  now,
  revisions = [],
  task,
}) {
  const [delta, tick] = useState(0)
  const live = remaining != null
  React.useEffect(() => {
    tick(0)
    if (!live) return
    const since = performance.now()
    const id = setInterval(
      () => tick(Math.min(3, (performance.now() - since) / 1000)),
      200,
    )
    return () => clearInterval(id)
  }, [now, live])
  const current = rows.find((r) => active(r.status))
  const blocked = rows.find((r) =>
    ["failed", "timeout", "check_failed"].includes(r.status),
  )
  const seconds = elapsed + delta
  const left = Math.max(0, remaining - delta)
  const over = current && current.elapsed + delta > current.estimate
  const progress =
    status === "passed"
      ? 100
      : Math.min(
          99,
          (100 * seconds) /
            Math.max(
              0.01,
              seconds +
                (live
                  ? left
                  : rows
                      .filter((r) => !done(r.status))
                      .reduce((t, r) => t + r.estimate, 0)),
            ),
        )
  const revision = revisions.at(-1)
  const working = revision && revision.review.time > started
  const track = (stage) => revision?.log.filter((e) => e.stage === stage).at(-1)
  const problem = task.state === "Needs attention"
  const busy = [
    "Revising",
    "Revision requested",
    "Preparing review",
    "Creating",
  ].includes(task.state)
  const duration = (s) =>
    s >= 3600
      ? Math.floor(s / 3600) + "h " + Math.floor((s % 3600) / 60) + "m"
      : clock(s)
  const total = (a) => Math.max(0, (a.end ?? now + delta) - a.start)
  const longest = Math.max(1, ...attempts.map(total))
  const end = live ? now + remaining : started + elapsed
  return (
    <section className="dashboard">
      <nav>
        <strong>
          <i className="brand">
            <i />
            <i />
            <i />
          </i>
          Task Console
        </strong>
        <span>
          <code>Task {task.id.slice(0, 8)}</code>
          <em className={problem ? "stop" : busy ? "live" : "ok"}>
            {task.state}
          </em>
        </span>
      </nav>
      <h1>{title}</h1>
      <section className="taskMetrics">
        {[
          ["Iterations", task.iterations],
          ["Owner revisions", task.revisions],
          ["Renders", task.renders],
          ["Step retries", task.retries],
          ["Runner time", duration(task.active + delta)],
          ["Total elapsed", duration(task.elapsed + delta)],
        ].map(([name, value]) => (
          <div key={name}>
            <small>{name}</small>
            <strong>{value}</strong>
          </div>
        ))}
      </section>
      {revision && (
        <section className="feedback">
          <header>
            <b>
              Revision {revisions.length} · {clock(revision.review.at)}
            </b>
            <code>{stamp(revision.review.time)} IST</code>
          </header>
          <p>{revision.review.note}</p>
          {["Revise reel", "Improve create-video"].map((stage) => {
            const item = track(stage)
            return (
              <div key={stage}>
                <b>{stage}</b>
                <em
                  className={
                    item?.status === "passed"
                      ? "ok"
                      : item?.status === "running"
                        ? "live"
                        : item?.status === "failed"
                          ? "stop"
                          : ""
                  }
                >
                  {item?.status || "queued"}
                </em>
                <p>{item?.detail}</p>
              </div>
            )
          })}
          <details>
            <summary>Review history & evidence</summary>
            {revisions.map((r) => (
              <section key={r.review.time}>
                <b>
                  {r.review.sha256.slice(0, 12)} · {clock(r.review.at)}
                </b>
                <p>{r.review.note}</p>
                <p>{r.brief?.diagnosis}</p>
                {r.log.map((e) => (
                  <p key={e.time}>
                    <code>{stamp(e.time)}</code> {e.stage} · {e.detail}
                  </p>
                ))}
              </section>
            ))}
          </details>
        </section>
      )}
      {!working && (
        <>
          <div className="heroRun">
            <div className="metrics">
              <div>
                <small>
                  {live
                    ? "Iteration ETA"
                    : blocked
                      ? "Last attempt"
                      : "Verified"}{" "}
                  · IST
                </small>
                <strong>{over ? "Over estimate" : stamp(end)}</strong>
              </div>
              <div>
                <small>Iteration {task.iterations}</small>
                <strong>{clock(seconds)}</strong>
              </div>
              <div>
                <small>{live ? "Time left" : "Steps verified"}</small>
                <strong>
                  {live
                    ? over
                      ? "Updating"
                      : clock(left)
                    : rows.filter((r) => done(r.status)).length +
                      " / " +
                      rows.length}
                </strong>
              </div>
            </div>
            <div className="trackHead">
              <b>
                {current
                  ? names[current.name] || current.name
                  : blocked
                    ? "Needs revision"
                    : "Checks complete"}{" "}
                {current?.status === "verifying" ? " · Verifying" : ""}
              </b>
              <span>
                {live
                  ? "~" + Math.floor(progress) + "% of estimated time"
                  : blocked
                    ? "Reworking " + (names[blocked.name] || blocked.name)
                    : "100%"}
              </span>
            </div>
            <div
              className="rail"
              role="progressbar"
              aria-label="Estimated iteration progress"
              aria-valuenow={Math.floor(progress)}
            >
              <div
                className={live ? "motion" : blocked ? "stopFill" : "okFill"}
                style={{ width: progress + "%" }}
              />
            </div>
            <div className="scale">
              <span>{stamp(started)}</span>
              <span>
                {live ? "ETA " : ""}
                {stamp(end)} IST
              </span>
            </div>
          </div>
          <div className="stageList">
            {rows.map((r, i) => (
              <details className="stage" key={r.name}>
                <summary>
                  <i
                    className={
                      done(r.status)
                        ? "ok"
                        : active(r.status)
                          ? "live"
                          : r.status === "queued"
                            ? ""
                            : "stop"
                    }
                  >
                    {done(r.status) ? "✓" : i + 1}
                  </i>
                  <b>{names[r.name] || r.name}</b>
                  <span>
                    {r.status}
                    {r.attempt > 1 ? " · " + r.attempt : ""}
                  </span>
                  <div className="mini">
                    <div
                      className={active(r.status) ? "motion" : ""}
                      style={{
                        backgroundColor: colors[i % 4],
                        width:
                          (done(r.status)
                            ? 100
                            : Math.min(
                                99,
                                (100 *
                                  (r.elapsed +
                                    (active(r.status) ? delta : 0))) /
                                  Math.max(0.01, r.estimate),
                              )) + "%",
                      }}
                    />
                  </div>
                  <code>
                    {r.status === "queued"
                      ? "~" + clock(r.estimate)
                      : r.elapsed < 0.01
                        ? "<1s"
                        : clock(r.elapsed + (active(r.status) ? delta : 0))}
                  </code>
                  <span className="chev">⌄</span>
                </summary>
                <section>
                  <p>
                    Estimate {r.estimate}s ({r.basis}){" "}
                    {r.cpu != null && " · CPU " + r.cpu + "s"}{" "}
                    {r.bytes && " · " + r.bytes.toLocaleString() + " bytes"}
                  </p>
                  <pre>{show(r.evidence)}</pre>
                  {r.failures.length > 0 && (
                    <>
                      <b>Failed attempts</b>
                      {r.failures.map((f, j) => (
                        <pre key={j}>{f}</pre>
                      ))}
                    </>
                  )}
                </section>
              </details>
            ))}
          </div>
        </>
      )}
      {blocked && problem && (
        <div className="issue" role="alert">
          {blocked.failures.at(-1)}
        </div>
      )}
      <details className="history" open={status !== "passed"}>
        <summary>Iteration history · {attempts.length}</summary>
        <p>
          Started {stamp(task.started)} IST · {task.verified} verified
          iterations · {task.reused} reused steps · {task.failed} failed
          attempts
        </p>
        {attempts
          .slice()
          .reverse()
          .map((a, i) => (
            <details key={a.start}>
              <summary>
                <code>
                  #{a.iteration} · {stamp(a.start)}
                </code>
                <span>{a.status}</span>
                <div className="gantt">
                  {a.stages.map((s, j) => (
                    <i
                      key={j}
                      title={
                        (names[s.name] || s.name) +
                        " · " +
                        s.status +
                        " · " +
                        clock(total(s))
                      }
                      style={{
                        left: ((s.start - a.start) / longest) * 100 + "%",
                        width: Math.max(0.3, (total(s) / longest) * 100) + "%",
                        backgroundColor:
                          colors[rows.findIndex((r) => r.name === s.name) % 4],
                      }}
                    />
                  ))}
                </div>
                <code>{clock(total(a))}</code>
              </summary>
              {a.stages.map((s, j) => (
                <p key={j}>
                  <b>{names[s.name] || s.name}</b> · {s.status} ·{" "}
                  {clock(total(s))} {s.reason}
                </p>
              ))}
            </details>
          ))}
      </details>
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
