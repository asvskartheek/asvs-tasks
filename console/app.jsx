import { ToggleGroup, ToggleGroupItem } from "./controls"
import { ChevronDown, Timer } from "lucide-react"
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

const fmt = (s) =>
  s == null
    ? "—"
    : s < 1
      ? Math.round(s * 1000) + "ms"
      : s < 60
        ? s.toFixed(2) + "s"
        : clock(s)
function quantile(values, p) {
  const v = values.filter(Number.isFinite).sort((a, b) => a - b)
  if (!v.length) return
  const i = (v.length - 1) * p
  return v[Math.floor(i)] + (v[Math.ceil(i)] - v[Math.floor(i)]) * (i % 1)
}
function Comparison({ record, decision, number }) {
  if (!record) return null
  return (
    <details className="compare">
      <summary>
        Opening test {number} · Previous cut{" "}
        {record.results.A.meets ? "passed" : "failed"} → Revision{" "}
        {record.results.B.meets ? "passed" : "failed"}{" "}
        {decision &&
          (decision.action === "revise"
            ? " · Owner requested changes"
            : " · " + decision.action)}
      </summary>
      <b>{record.openings.criterion}</b>
      <div>
        {["A", "B"].map((k, i) => (
          <section key={k}>
            <small>
              {i ? "Revision · 10s = start of cut" : "Original"} ·{" "}
              {record.hashes[i].slice(0, 12)}
            </small>
            {record.results[k].evidence}
          </section>
        ))}
      </div>
      {decision && (
        <p>
          <b>Owner · {clock(decision.at)}</b> {decision.note}
        </p>
      )}
    </details>
  )
}

const stageNames = {
  story_check: "Script",
  observations: "Script",
  voice_check: "Narration",
  video_check: "Render",
  visual_check: "Visual review",
  visual_review: "Visual review",
}
const shortTime = (s) => (s == null ? "—" : s < 0.001 ? "<1 ms" : fmt(s))
const methods = ["Code", "D1", "Agent", "Human"]
function collect(attempts, decisions, revisions) {
  const results = []
  const add = (a, r) =>
    results.push({
      ...r,
      n: a.iteration,
      id: r.id || a.iteration + "-" + results.length,
    })
  for (const a of attempts) {
    for (const s of a.stages) {
      const step = names[s.name] || s.name
      const items = s.observations || []
      for (const item of items) add(a, { step, ...item, stepLabel: step })
      if (
        s.check &&
        s.status === "failed" &&
        items.length &&
        !items.some((e) => ["flagged", "failed", "unparsed"].includes(e.status))
      )
        add(a, {
          stepLabel: step,
          method: "Code",
          name: "Verification failure",
          status: "failed",
          start: s.end,
          evidence: s.reason,
        })
      if (s.agent && !items.some((e) => e.method === "Agent")) {
        add(a, {
          stepLabel: step,
          method: "Agent",
          name: s.agent,
          start: s.name === "script" ? s.boundary : s.start,
          status: done(s.status) ? "passed" : "flagged",
          evidence: s.reason || s.evidence,
          legacy: true,
        })
      }
      if (
        s.check &&
        !items.some((e) => e.method === "Code") &&
        !(items.length && s.status === "failed")
      )
        add(a, {
          stepLabel: step,
          method: "Code",
          name:
            {
              script: "Story verifier · includes agent",
              voice: "Voice, timing and levels",
              render: "Picture and sound",
              "visual-review": "Visual score thresholds",
            }[s.name] || step,
          start: s.boundary ?? s.start,
          seconds: s.verify,
          status: s.status,
          evidence: s.reason || s.evidence,
          check: s.check,
          sha256: s.sha256,
        })
    }
    for (const r of a.replay || [])
      add(a, {
        ...r,
        stepLabel: stageNames[r.step.split(".")[0]],
        replay: true,
      })
  }
  for (const d of decisions) {
    const a = attempts.findLast(
      (a) =>
        a.status === "Verified" &&
        a.end <= d.time &&
        a.stages.some((s) => s.name === "render" && s.sha256 === d.sha256),
    )
    if (!a) continue
    const ready = revisions[a.revision - 1]?.log.findLast(
      (e) =>
        e.stage === "Revise reel" &&
        e.status === "passed" &&
        e.time >= a.end &&
        e.time <= d.time,
    )
    add(a, {
      method: "Human",
      name: "Owner decision",
      stepLabel: "Review",
      start: d.time,
      status: d.action,
      seconds: d.time - (ready?.time ?? a.end),
      evidence: d.note,
      sha256: d.sha256,
      at: d.at,
      estimated: !ready,
    })
  }
  for (const r of revisions) {
    const records = r.usage || []
    for (const item of records) {
      const a = attempts.findLast((a) => a.start <= item.start)
      if (a) add(a, { ...item, stepLabel: "Revision" })
    }
    for (const [i, e] of r.log.entries()) {
      if (e.stage !== "Comparison") continue
      const from = r.log
        .slice(0, i)
        .findLast(
          (x) => x.stage === "Improve create-video" && x.status === "running",
        )
      if (
        records.some(
          (x) =>
            x.name === "Opening comparison" &&
            x.start >= from?.time &&
            x.start <= e.time,
        )
      )
        continue
      const a = attempts.findLast((a) => a.start <= e.time)
      if (a)
        add(a, {
          method: "Agent",
          name: "Opening comparison",
          stepLabel: "Revision",
          status: e.status,
          start: from?.time ?? e.time,
          seconds: from ? e.time - from.time : null,
          evidence: e.detail,
          comparison: true,
        })
    }
  }
  return results.sort(
    (a, b) =>
      b.n - a.n ||
      (a.calibration ? 1 : a.replay ? 2 : 0) -
        (b.calibration ? 1 : b.replay ? 2 : 0) ||
      a.start - b.start ||
      methods.indexOf(a.method) - methods.indexOf(b.method),
  )
}
const labels = {
  "Visual score thresholds": "Did every visual score reach 3 out of 4?",
  "Visual review": "Score the hook, subject, composition and pacing",
  "Story review": "Review facts, story and visual direction",
  "Story assessment": "Review facts, story and visual direction",
  "Visual assessment": "Score the hook, subject, composition and pacing",
  "Story verifier · includes agent": "Validate the script and its review",
  "Voice, timing and levels": "Check the narrator, pacing and volume",
  "Picture and sound": "Check video playback and audio quality",
  "Voice and scene binding": "Do the voice and scene count match the script?",
  "Pronunciation and spoken text":
    "Check approved pronunciations and spoken lines",
  "PCM, clipping and silence": "Check voice clips for distortion or silence",
  "Narration pacing": "Does the narration fit the video?",
  "Native pronunciation records": "Are all declared names approved for speech?",
  "Names found by reviewer": "Did the reviewer find any undeclared names?",
  "Scene plan, spoken text and pacing":
    "Check scene count, dialogue and pacing",
  "Decode picture and sound": "Can every video frame and audio sample play?",
  "Match story and narration hashes":
    "Does this cut use the verified script and audio?",
  "Codec, dimensions and frame rate": "Check video format, size and frame rate",
  "Duration and frame diversity": "Check video length and movement",
  "Audio duration": "Does audio length match the video?",
  "Soundtrack level": "Is the soundtrack volume in range?",
  "Opening comparison": "Compare the first six seconds of both cuts",
  "Owner decision": "Approve, reject or request changes",
  "Model startup": "Load the local model",
  Hook: "Does the opening score at least 3/4?",
  Specificity: "Does subject detail score at least 3/4?",
  Progression: "Does visual progression score at least 3/4?",
  Composition: "Does composition score at least 3/4?",
}
const checkName = (r) =>
  r.questions
    ? r.name + " · " + r.questions.length + " questions"
    : r.question || labels[r.name] || r.name
const series = {
  script: "#7163c8",
  voice: "#199787",
  render: "#4577d6",
  "visual-review": "#dd8538",
  other: "#a5afc0",
}
function DurationChart({ attempts, total, num, onPick }) {
  const longest = Math.max(1, ...attempts.map(total))
  const unit =
    [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800].find(
      (x) => x * 4 >= longest,
    ) ?? Math.ceil(longest / 4)
  const ceiling = Math.ceil(longest / unit) * unit
  const ticks = Array.from({ length: ceiling / unit + 1 }, (_, i) => i * unit)
  const legend = { ...names, other: "Overhead" }
  return (
    <>
      <div className="legend">
        {Object.entries(series).map(([k, color]) => (
          <span key={k}>
            <i style={{ background: color }} />
            {legend[k]}
          </span>
        ))}
      </div>
      <div className="bars">
        {ticks.map((t) => (
          <div
            key={t}
            className="tick"
            style={{ bottom: (100 * t) / ceiling + "%" }}
          >
            <span>{clock(t)}</span>
          </div>
        ))}
        {attempts.map((a) => {
          const duration = total(a)
          const widths = { other: duration }
          for (const s of a.stages) {
            const key = Object.hasOwn(names, s.name) ? s.name : "other"
            const length = Math.min(
              widths.other,
              Math.max(0, (s.end ?? a.end ?? a.start + duration) - s.start),
            )
            widths.other -= length
            widths[key] = (widths[key] || 0) + length
          }
          const parts = Object.keys(series).filter((k) => widths[k] > 0)
          const label = [
            "#" + a.iteration + " · " + a.status + " · " + shortTime(duration),
            ...parts.map((k) => legend[k] + " " + shortTime(widths[k])),
          ].join("\n")
          return (
            <button
              key={a.start}
              title={label}
              aria-label={label}
              aria-pressed={num === a.iteration}
              onClick={() => onPick(a.iteration)}
            >
              {parts.map((k) => (
                <i
                  key={k}
                  data-state={a.status}
                  data-stage={k}
                  style={{
                    height: (100 * widths[k]) / ceiling + "%",
                    background: series[k],
                  }}
                />
              ))}
            </button>
          )
        })}
      </div>
    </>
  )
}
function Batch({ r }) {
  const [trial, setTrial] = useState({})
  return (
    <section className="batch">
      <small>
        Probability of yes · {r.questions.length} questions in one call
      </small>
      {r.questions.map((q) => {
        const threshold = trial[q.key] ?? q.threshold
        const flagged =
          threshold != null &&
          (q.minimum ? q.probability < threshold : q.probability >= threshold)
        return (
          <div key={q.key}>
            <header>
              <b>{q.question}</b>
              <strong>{(100 * q.probability).toFixed(2)}%</strong>
            </header>
            <div className="prob">
              <div style={{ width: q.probability * 100 + "%" }} />
              {threshold != null && (
                <i style={{ left: threshold * 100 + "%" }} />
              )}
            </div>
            <details>
              <summary>
                {q.threshold == null
                  ? "Advisory"
                  : (q.minimum ? "Minimum " : "Flag at ") +
                    (q.threshold * 100).toFixed(1) +
                    "%"}{" "}
                · Preview threshold
              </summary>
              <input
                type="range"
                min="0"
                max="1"
                step=".001"
                aria-label={q.question}
                value={threshold ?? 0.5}
                onChange={(e) =>
                  setTrial({ ...trial, [q.key]: Number(e.target.value) })
                }
              />
              <small>
                {q.minimum ? "Flag below " : "Flag at or above "}
                {((threshold ?? 0.5) * 100).toFixed(1)}% ·{" "}
                {(
                  threshold == null
                    ? q.minimum
                      ? q.probability < 0.5
                      : q.probability >= 0.5
                    : flagged
                )
                  ? "Would stop"
                  : "Would continue"}
              </small>
            </details>
          </div>
        )
      })}
      {r.sample && <p>{r.sample}</p>}
    </section>
  )
}
function Reading({ row: r, wall }) {
  if (!r) return <aside>No checks recorded for this selection.</aside>
  const human = r.method === "Human"
  const agent = r.method === "Agent"
  const fields = human
    ? [
        [
          "Review wait" + (r.estimated ? " · upper bound" : ""),
          shortTime(r.seconds),
        ],
        ["Playhead", clock(r.at)],
      ]
    : agent
      ? [
          ["Model", r.models?.join(", ") || "Unreported"],
          [
            r.comparison ? "Comparison time" : "Agent time",
            shortTime(r.status === "running" ? wall - r.start : r.seconds),
          ],
          ["Input tokens", r.input_tokens],
          ["Output tokens", r.output_tokens],
          ["Cache read", r.cache_read_input_tokens],
          ["Cache write", r.cache_creation_input_tokens],
          ["Estimated cost", r.usd != null ? "$" + r.usd.toFixed(5) : null],
        ]
      : [
          ["CPU time", shortTime(r.cpu)],
          [
            "Process peak",
            r.peak_mb != null ? r.peak_mb.toFixed(1) + " MiB" : null,
          ],
        ]
  const attrs = [
    "frames",
    "distinct",
    "width",
    "height",
    "fps",
    "samples",
    "mean_db",
    "scenes",
    "words",
    "clips",
    "ratio",
    "score",
    "minimum",
  ].filter((k) => r[k] != null)
  return (
    <aside>
      <header>
        <small>
          #{r.n} · {r.stepLabel} · {stamp(r.start)} IST
        </small>
        <Verdict value={r.status} />
      </header>
      <h2>{checkName(r)}</h2>
      {r.name === "Visual score thresholds" && (
        <p>Code applies the cutoff after the agent scores the frames.</p>
      )}
      {!human && !agent && (
        <small>
          Runtime ·{" "}
          {shortTime(r.status === "running" ? wall - r.start : r.seconds)}
        </small>
      )}
      {r.replay && (
        <small>
          {r.calibration ? "Offline calibration" : "Local recheck"} · separate
          from the original run
        </small>
      )}
      {r.model && <p>{r.model}</p>}
      <dl>
        {fields.map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v ?? "—"}</dd>
          </div>
        ))}
      </dl>
      {r.questions && <Batch key={r.id} r={r} />}
      {r.question && (
        <>
          <p>“{r.sample}”</p>
          <small>
            D1 probability of yes · {(100 * r.probability).toFixed(1)}%
          </small>
        </>
      )}
      {attrs.length > 0 && (
        <p>{attrs.map((k) => k.replace("_", " ") + " " + r[k]).join(" · ")}</p>
      )}
      {r.evidence && (
        <pre>
          {show(r.evidence).replace(/^\S+\.py exited \d+: (BLOCKED: )?/, "")}
        </pre>
      )}
      {r.sha256 && (
        <details>
          <summary>SHA-256</summary>
          <pre>{r.sha256}</pre>
        </details>
      )}
    </aside>
  )
}
function Verdict({ value }) {
  return (
    <span className="verdict" data-value={value}>
      {value}
    </span>
  )
}
function Explorer({ attempts, decisions, revisions, wall, total }) {
  const [num, choose] = useState(0)
  const [method, filter] = useState("All")
  const [item, select] = useState(null)
  const history = collect(attempts, decisions, revisions)
  const subset = history.filter((r) => !num || r.n === num)
  const list = subset.filter((r) => method === "All" || r.method === method)
  const row =
    list.find((r) => r.id === item) ||
    list.find((r) => r.status === "running") ||
    (method === "D1" && list.find((r) => r.questions)) ||
    list.find(
      (r) =>
        r.n === (num || attempts.length) && r.status === "failed" && !r.replay,
    ) ||
    list[0]

  const chosen = attempts[num - 1]
  return (
    <section className="explorer">
      <div className="iterationPlot">
        <header>
          <small>Run duration</small>
          <strong>
            {chosen
              ? "Iteration " + num + " · " + shortTime(total(chosen))
              : attempts.length + " iterations started"}
          </strong>
          <select
            aria-label="Iteration"
            value={num}
            onChange={(e) => {
              choose(Number(e.target.value))
              select(null)
              filter("All")
            }}
          >
            <option value="0">Full task</option>
            {attempts.map((a) => (
              <option value={a.iteration} key={a.start}>
                #{a.iteration} · {a.revision ? "R" + a.revision : "Original"} ·{" "}
                {a.status}
              </option>
            ))}
          </select>
        </header>
        <DurationChart
          attempts={attempts}
          total={total}
          num={num}
          onPick={(n) => {
            choose(n === num ? 0 : n)
            filter("All")
            select(null)
          }}
        />
        <div className="groups">
          {[...new Set(attempts.map((a) => a.revision))].map((n) => (
            <span
              key={n}
              style={{ flex: attempts.filter((a) => a.revision === n).length }}
            >
              {n ? "R" + n : "Original"}
            </span>
          ))}
        </div>
        {chosen && (
          <div className="times">
            {chosen.stages.map((s) => (
              <details key={s.start}>
                <summary>
                  {names[s.name]} · {shortTime(total(s))}
                </summary>
                <small>
                  {s.status} · Attempt {s.attempt}
                </small>
                {s.source
                  ? "Reused from #" + s.source
                  : "Do " +
                    shortTime(s.work) +
                    " · Verify " +
                    shortTime(s.verify)}
                <pre>{s.reason}</pre>
              </details>
            ))}
          </div>
        )}
      </div>
      <header className="checkhead">
        <h2>Checks</h2>
        <ToggleGroup
          type="single"
          aria-label="Check method"
          value={method}
          onValueChange={(v) => {
            if (v) {
              filter(v)
              select(null)
            }
          }}
        >
          {["All", ...methods].map((m) => (
            <ToggleGroupItem key={m} value={m} data-method={m}>
              {m}
              {m !== "All" && (
                <span>
                  {subset
                    .filter((r) => r.method === m && !r.setup)
                    .reduce((n, r) => n + (r.questions?.length ?? 1), 0)}
                </span>
              )}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      </header>
      <div className="workbench">
        <div className="rows" key={method + num}>
          {list.map((r, index) => (
            <React.Fragment key={r.id}>
              {(index === 0 ||
                list[index - 1].n !== r.n ||
                list[index - 1].calibration !== r.calibration ||
                !!list[index - 1].replay !== !!r.replay) && (
                <div className="sequence">
                  #{r.n} ·{" "}
                  {r.calibration
                    ? "D1 calibration"
                    : r.replay
                      ? "Earlier diagnostic replay"
                      : "Original execution"}{" "}
                  · {stamp(r.start)} IST
                </div>
              )}
              <button
                key={r.id}
                aria-pressed={r === row}
                onClick={() => select(r.id)}
              >
                <span>
                  <b>{checkName(r)}</b>
                  <small className="method" data-method={r.method}>
                    {r.method}
                  </small>
                </span>
                <Verdict value={r.status} />
                <code>
                  {r.method === "Human" ? "Wait " : ""}
                  {shortTime(
                    r.status === "running"
                      ? Math.max(0, wall - r.start)
                      : r.seconds,
                  )}
                </code>
              </button>
            </React.Fragment>
          ))}
        </div>
        <Reading row={row} wall={wall} />
      </div>
    </section>
  )
}
function TimeLedger({
  attempts,
  now,
  revisions,
  decisions,
  task,
  live,
  total,
}) {
  const latest = attempts.at(-1)
  const phase = latest.stages.at(-1)
  const revision = revisions.at(-1)
  const last = revision?.log.at(-1)
  const ended = ["Approved", "Rejected"].includes(task.state)
  const stop = ended ? task.started + task.elapsed : now
  const gaps = attempts.flatMap((a, i) => {
    if (!a.end) return []
    const until = attempts[i + 1]?.start ?? stop
    const marks = [
      a.end,
      ...decisions.map((d) => d.time),
      ...revisions.flatMap((r) => r.log.map((l) => l.time)),
      until,
    ]
      .filter((t) => t >= a.end && t <= until)
      .sort((a, b) => a - b)
    return marks.slice(1).flatMap((end, j) => {
      const start = marks[j]
      if (end <= start) return []
      const decision = decisions.find((d) => d.time >= a.end && d.time <= start)
      const log = revisions
        .flatMap((r) => r.log)
        .filter((e) => e.time >= a.end && e.time <= start)
      const event = log.at(-1)
      const failed =
        log.findLast((e) => e.stage === "Revise reel")?.status === "failed"
      const ready =
        log.findLast((e) => e.stage === "Revise reel")?.status === "passed"
      const kind =
        decision && (!event || event.time < decision.time)
          ? "Dispatch wait"
          : failed
            ? "Stopped wait"
            : a.status === "Verified" && !decision && (ready || !a.revision)
              ? "Review wait"
              : event?.status === "running"
                ? "Revision work"
                : "Unclassified"
      return [{ kind, start, end, n: a.iteration }]
    })
  })
  const wait = gaps
    .filter((g) => g.kind.endsWith("wait"))
    .reduce((n, g) => n + g.end - g.start, 0)
  const sums = {}
  for (const g of gaps) sums[g.kind] = (sums[g.kind] || 0) + g.end - g.start
  const current = gaps.at(-1)
  const moving = live && phase && !phase.end
  const activeRevision =
    revision &&
    last &&
    !ended &&
    (last.status === "running" ||
      revision.log.findLast((e) => e.stage === "Revise reel")?.status ===
        "running")
  return (
    <details className="ledger">
      <summary>
        <Timer size={17} />
        {live ? (
          <b>
            #{latest.iteration} · {clock(total(latest))}{" "}
            {moving &&
              " · " +
                (names[phase.name] || phase.name) +
                " " +
                clock(total(phase))}{" "}
            {moving &&
              phase.boundary &&
              " · Verify " + clock(now - phase.boundary)}
          </b>
        ) : !ended && current ? (
          <b>
            {current.kind} · {clock(now - current.start)}
          </b>
        ) : (
          <b>Time breakdown</b>
        )}
        {activeRevision && (
          <span>
            R{revisions.length} · {clock(now - revision.review.time)}
          </span>
        )}
        <b>Wait · {clock(wait)}</b>
        <span>
          Runner · {clock(attempts.reduce((n, a) => n + total(a), 0))}
        </span>
        <ChevronDown size={15} />
      </summary>
      <div className="counts">
        {Object.entries(sums).map(([k, v]) => (
          <div key={k}>
            {k}
            <strong>{clock(v)}</strong>
          </div>
        ))}
      </div>
      <div className="gaps">
        {gaps
          .slice()
          .reverse()
          .map((g) => (
            <p key={g.start}>
              #{g.n} · {stamp(g.start)} – {stamp(g.end)} IST · {g.kind} ·{" "}
              {fmt(g.end - g.start)}
            </p>
          ))}
      </div>
    </details>
  )
}
function Run({
  decisions = [],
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
  const [instant, tick] = useState(now)
  const wall = Math.max(instant, now)
  const delta = remaining != null ? wall - now : 0
  const live = remaining != null
  React.useEffect(() => {
    tick(now)
    if (["Approved", "Rejected"].includes(task.state)) return
    const since = performance.now()
    const id = setInterval(
      () => tick(now + (performance.now() - since) / 1000),
      200,
    )
    return () => clearInterval(id)
  }, [now, task.state])
  const ended = ["Approved", "Rejected"].includes(task.state)
  const current = rows.find((r) => active(r.status))
  const last = attempts.at(-1)
  const total = (a) => Math.max(0, (a.end ?? wall) - a.start)
  const seconds = total(last)
  const left = Math.max(0, remaining - delta)
  const progress = live
    ? Math.min(99, (100 * seconds) / Math.max(0.01, seconds + left))
    : (100 * rows.filter((r) => done(r.status)).length) /
      Math.max(1, rows.length)
  const duration = (s) =>
    s < 3600
      ? clock(s)
      : Math.floor(s / 3600) + ":" + clock(s % 3600).padStart(5, "0")
  const failed = last.stages.findLast((s) =>
    ["timeout", "failed", "check_failed"].includes(s.status),
  )
  return (
    <section className="dashboard">
      <nav>
        <b>Task Console</b>
        <em className={live ? "live" : ""}>{task.state}</em>
      </nav>
      <h1>{title}</h1>
      <section className="overview">
        <header>
          <b>
            {live
              ? names[current?.name] || "Running"
              : failed && task.state === "Needs attention"
                ? "Stopped at " + names[failed.name]
                : task.state}
          </b>
          {live && (
            <span className="eta">
              {left ? "ETA " + stamp(wall + left) + " IST" : "Over estimate"}
            </span>
          )}
          <span className="elapsed">
            {duration(task.elapsed + (ended ? 0 : wall - now))} elapsed
          </span>
        </header>
        <div
          className="rail"
          role="progressbar"
          aria-label="Iteration progress"
          aria-valuenow={Math.floor(progress)}
        >
          <div
            className={live ? "motion" : failed ? "paused" : ""}
            style={{ width: progress + "%" }}
          />
        </div>
        <TimeLedger
          attempts={attempts}
          now={wall}
          revisions={revisions}
          decisions={decisions}
          task={task}
          live={live}
          total={total}
        />
      </section>
      <Explorer
        attempts={attempts}
        decisions={decisions}
        revisions={revisions}
        wall={wall}
        total={total}
      />
      <details className="analysis">
        <summary>Performance & stage outcomes</summary>
        <p>
          {task.renders} renders · {task.retries} retries · {task.reused} reused
          steps · {task.verified} verified iterations
        </p>
        {Object.entries(names).map(([name, label]) => {
          const all = attempts.flatMap((a) =>
            a.stages.filter((s) => s.name === name),
          )
          const measured = all.filter((s) => s.work != null)
          const enters = attempts.filter((a) =>
            a.stages.some((s) => s.name === name),
          ).length
          const advanced = all.filter((s) => done(s.status)).length
          return (
            <p key={name}>
              <b>{label}</b> · {advanced} of {enters} advanced · Median{" "}
              {fmt(quantile(measured.map(total), 0.5))} · P95{" "}
              {fmt(quantile(measured.map(total), 0.95))}
            </p>
          )
        })}
      </details>
      {revisions.length > 0 && (
        <details className="analysis">
          <summary>
            Improve create-video · {revisions.length} owner revisions
          </summary>
          {revisions.map((r, i) => (
            <section key={r.review.time}>
              <b>Revision {i + 1}</b>
              <p>{r.review.note}</p>
              <p>{r.brief?.criterion}</p>
              <Comparison
                number={i + 1}
                record={r.comparison}
                decision={decisions.find(
                  (d) => d.sha256 === r.comparison?.hashes[1],
                )}
              />
              {r.log.map((e) => (
                <p key={e.time}>
                  <code>{stamp(e.time)}</code> {e.stage} · {e.detail}
                </p>
              ))}
            </section>
          ))}
        </details>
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
