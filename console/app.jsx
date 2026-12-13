import UiReview from "./UiReview"
import CodeReview from "./CodeReview"
import { VideoReview } from "./VideoReview"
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
        !s.agent &&
        items.length &&
        !items.some((e) => ["flagged", "failed", "unparsed"].includes(e.status))
      )
        add(a, {
          stepLabel: step,
          method: s.loopback || "Code",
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
        !(s.name === "visual-review" && s.agent) &&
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
function intervals(attempt, duration) {
  const end = attempt.start + duration
  const cuts = [
    ...new Set([
      attempt.start,
      end,
      ...attempt.stages.flatMap((s) => [s.start, s.end ?? end]),
    ]),
  ]
    .filter((t) => t >= attempt.start && t <= end)
    .sort((a, b) => a - b)
  return cuts.slice(1).flatMap((t, i) => {
    const active = attempt.stages.filter(
      (s) => s.start <= cuts[i] && (s.end ?? end) >= t,
    )
    return active.length
      ? [
          {
            name: active.length > 1 ? "overlap" : active[0].name,
            seconds: t - cuts[i],
          },
        ]
      : []
  })
}
function DurationChart({ attempts, total, num, onPick }) {
  const longest = Math.max(1, ...attempts.map(total))
  const unit =
    [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800].find(
      (x) => x * 4 >= longest,
    ) ?? Math.ceil(longest / 4)
  const ceiling = Math.ceil(longest / unit) * unit
  const ticks = Array.from({ length: ceiling / unit + 1 }, (_, i) => i * unit)
  const [by, setBy] = useState("Stages")
  const byMethod = by === "Checks"
  const keys = [
    ...new Set(attempts.flatMap((a) => a.stages.map((s) => s.name))),
  ]
  if (
    attempts.some((a) =>
      intervals(a, total(a)).some((i) => i.name === "overlap"),
    )
  )
    keys.push("overlap")
  const labels = Object.fromEntries(keys.map((k) => [k, names[k] || k]))
  const palette = Object.fromEntries(
    keys.map((k, i) => [k, series[k] || Object.values(series)[i % 4]]),
  )
  if (keys.includes("overlap")) {
    labels.overlap = "Parallel work"
    palette.overlap = "#9652bc"
  }
  const legend = byMethod
    ? { Code: "Code", D1: "D1", Agent: "Agent", other: "Other run time" }
    : { ...labels, other: "Overhead" }
  const colors = byMethod
    ? { Code: "#2553b5", D1: "#00715e", Agent: "#7842af", other: "#c6d1e3" }
    : { ...palette, other: series.other }
  return (
    <>
      <div className="legend">
        <ToggleGroup
          type="single"
          value={by}
          aria-label="Stack by"
          onValueChange={(v) => v && setBy(v)}
        >
          {["Stages", "Checks"].map((k) => (
            <ToggleGroupItem key={k} value={k}>
              {k}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        {Object.entries(colors).map(([k, color]) => (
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
            if (byMethod) {
              for (const item of s.observations || []) {
                for (const part of [item, ...(item.scores || [])]) {
                  const d = Math.min(
                    widths.other,
                    part.seconds ??
                      (part.status === "running"
                        ? Math.max(0, a.start + duration - part.start)
                        : 0),
                  )
                  widths.other -= d
                  widths[part.method] = (widths[part.method] || 0) + d
                }
              }
              continue
            }
          }
          if (!byMethod)
            for (const { name, seconds } of intervals(a, duration)) {
              widths.other = Math.max(0, widths.other - seconds)
              widths[name] = (widths[name] || 0) + seconds
            }
          const parts = Object.keys(colors).filter((k) => widths[k] > 0)
          const label = [
            "#" +
              a.iteration +
              " · " +
              (a.failure ? "Failed" : a.status) +
              " · " +
              shortTime(duration),
            ...(a.failure
              ? [a.failure.method + " failed · " + a.failure.reason]
              : []),
            ...parts.map((k) => legend[k] + " " + shortTime(widths[k])),
          ].join("\n")
          return (
            <button
              key={a.start}
              title={label}
              data-number={a.iteration}
              data-outcome={a.failure ? "failed" : a.status}
              style={{ "--top": (100 * duration) / ceiling + "%" }}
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
                    background: colors[k],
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
          ...(r.scope ? [["Scope", r.scope]] : []),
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
      {r.scores && (
        <section className="judgment">
          {r.finding && <b>{r.finding}</b>}
          {r.scores.map((score) => (
            <details key={score.id} open={score.status === "failed"}>
              <summary>
                {score.name} · {score.score}/4 at {score.at}s
              </summary>
              <p>{score.evidence}</p>
              <small>
                Minimum {score.minimum}/4{" "}
                {score.seconds != null && " · Code " + shortTime(score.seconds)}
              </small>
            </details>
          ))}
        </section>
      )}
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
      (r) => r.id === attempts[(num || attempts.length) - 1]?.failure?.id,
    ) ||
    list.find(
      (r) =>
        r.n === (num || attempts.length) && r.status === "failed" && !r.replay,
    ) ||
    list[0]

  const chosen = attempts[num - 1]
  const activeRow = useRef(null)
  React.useLayoutEffect(() => {
    if (!activeRow.current || item) return
    const el = activeRow.current,
      pane = el.parentElement
    const diff =
      el.getBoundingClientRect().top - pane.getBoundingClientRect().top
    if (diff < 0 || diff + el.offsetHeight > pane.clientHeight)
      pane.scrollTop += diff - pane.clientHeight / 2
  }, [num, method, row?.id, item])
  return (
    <section className="explorer">
      <div className="iterationPlot">
        <header>
          <small>Run duration</small>
          <strong>
            {chosen
              ? "Iteration " + num + " · " + shortTime(total(chosen))
              : attempts.length +
                (attempts.length === 1 ? " iteration" : " iterations")}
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
                {a.failure ? a.failure.method + " failed" : a.status}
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
        {chosen?.failure && (
          <button
            className="failedRun"
            onClick={() => {
              filter(
                chosen.failure.method === "Worker"
                  ? "All"
                  : chosen.failure.method,
              )
              select(chosen.failure.id)
            }}
          >
            #{num} · {chosen.failure.method} failed · {chosen.failure.reason}{" "}
            {chosen.skipped?.length > 0 &&
              " · Skipped " + chosen.skipped.join(", ")}{" "}
            →
          </button>
        )}
        {chosen && (
          <div className="times">
            {chosen.stages.map((s) => (
              <details key={s.start}>
                <summary>
                  {names[s.name] || s.name} · {shortTime(total(s))}
                </summary>
                <small>
                  {s.status} · Attempt {s.attempt}{" "}
                  {s.skipped?.length > 0 &&
                    " · Skipped " + s.skipped.join(", ")}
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
                      : "Run"}{" "}
                  · {stamp(r.start)} IST
                </div>
              )}
              <button
                key={r.id}
                ref={r === row ? activeRow : null}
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
  const ended = [
    "Published",
    "Rejected",
    "Completed",
    "Verified",
    "Session ended",
  ].includes(task.state)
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
        decision?.action === "approve"
          ? "Delivery"
          : decision && (!event || event.time < decision.time)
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
function ReviewHistory({ attempts }) {
  const [focus, select] = useState(null)
  const entries = attempts.flatMap((a) => {
    const scores = a.stages
      .flatMap((s) => s.observations || [])
      .flatMap((r) => r.scores || [r])
      .filter((r) => Number.isFinite(r.score))
    return scores.length ? [{ n: a.iteration, scores }] : []
  })
  if (!entries.length) return null
  const labels = [
    ...new Set(entries.flatMap((a) => a.scores.map((s) => s.name))),
  ]
  const latest = entries.at(-1).scores
  const current =
    entries.flatMap((a) => a.scores).find((s) => s.id === focus) ||
    latest.find((s) => s.status === "failed") ||
    latest[0]
  return (
    <section className="evolution">
      <div className="scoreTrack">
        <table>
          <thead>
            <tr>
              <th>Iteration</th>
              {labels.map((k) => (
                <th key={k}>{k}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {entries
              .slice()
              .reverse()
              .map(({ n, scores }) => (
                <tr key={n}>
                  <th>#{n}</th>
                  {labels.map((k) => {
                    const score = scores.find((e) => e.name === k)
                    return (
                      <td key={k}>
                        {score ? (
                          <button
                            data-result={score.status}
                            aria-pressed={score.id === current.id}
                            aria-label={
                              "Iteration " +
                              n +
                              " " +
                              k +
                              " " +
                              score.score +
                              " out of 4"
                            }
                            onClick={() => select(score.id)}
                          >
                            {score.score}/4
                          </button>
                        ) : (
                          "—"
                        )}
                      </td>
                    )
                  })}
                </tr>
              ))}
          </tbody>
        </table>
      </div>
      <p>
        <b>
          {current.name} · {current.at}s
        </b>{" "}
        {current.evidence}
      </p>
    </section>
  )
}
function Analysis({ cycles, revisions }) {
  const previews = revisions.flatMap((r) => r.previews || [])
  if (!cycles.length && !previews.length) return null
  const pending = cycles.find((c) => !c.review)
  const plateau = cycles.find((c) => c.plateau)
  const next = (cycles.filter((c) => !c.plateau).at(-1)?.last || 0) + 10
  const topic = (key) =>
    key
      .split(" · ")
      .map((x) => names[x] || x)
      .join(" · ")
  return (
    <details className="analysis learning" open={!!pending}>
      <summary>
        Iteration reviews ·{" "}
        {pending
          ? (pending.diagnosis ? "Error analysis · #" : "Analysis due at #") +
            pending.last
          : "Next at #" + next}
      </summary>
      {plateau && (
        <p>
          <b>
            {plateau.plateau[0][0]} stayed at {plateau.plateau[0][1]}/4 for{" "}
            {plateau.last - plateau.first + 1} runs
          </b>{" "}
          · Minimum {plateau.plateau[0][2]}/4
        </p>
      )}
      {!!previews.length && (
        <details>
          <summary>Preview attempts · {previews.length}</summary>
          {previews.map((p, i) => (
            <details key={p.start}>
              <summary>
                {stamp(p.start)} · {p.ready ? "Ready" : "Revise"} ·{" "}
                {shortTime(p.checks.reduce((sum, r) => sum + r.seconds, 0))}
              </summary>
              <p>{p.evidence}</p>
              {p.checks.map((c) => (
                <details key={c.id}>
                  <summary>
                    <b data-method={c.method}>{c.method}</b> · {c.name} ·{" "}
                    {shortTime(c.seconds)}
                  </summary>
                  <Reading
                    row={{ ...c, n: i + 1, stepLabel: "Storyboard preview" }}
                  />
                </details>
              ))}
            </details>
          ))}
        </details>
      )}
      {[...cycles].reverse().map((c) => (
        <details key={c.id} open={!c.review}>
          <summary>
            #{c.first}–{c.last} · {clock(c.seconds)} ·{" "}
            {c.causes.length
              ? topic(c.causes[0][0]) +
                " failed in " +
                c.causes[0][1] +
                " of " +
                (c.last - c.first + 1)
              : c.verified + " verified"}
          </summary>
          {c.diagnosis && (
            <section>
              {c.diagnosis.findings.map((f) => (
                <p key={f.title}>
                  <b>{f.title}</b> {f.detail}
                </p>
              ))}
              <p>
                <b>Next test</b> {c.diagnosis.test}
              </p>
            </section>
          )}
          {c.profile?.reviews > 0 && (
            <details>
              <summary>
                Evidence · {c.profile.reviews} scored reviews ·{" "}
                {c.profile.patterns} distinct score sets
              </summary>
              <p>
                {Object.entries(c.profile.variants)
                  .map(([name, n]) => topic(name) + " × " + n)
                  .join(" · ")}{" "}
                distinct files
              </p>
              {c.profile.cited.map((x) => (
                <p key={x.iteration + x.name}>
                  <b>
                    #{x.iteration} · {x.name} {x.at != null ? clock(x.at) : ""}
                  </b>{" "}
                  {x.evidence}
                </p>
              ))}
            </details>
          )}
          {c.review ? (
            <>
              <p>{c.review.diagnosis}</p>
              <p>
                <b>Change</b> {c.review.change}
              </p>
              <p>
                <b>Test</b> {c.review.test}
              </p>
            </>
          ) : (
            <p>
              {c.diagnosis
                ? "Retries paused pending a strategy change."
                : "Retries paused for diagnosis, a change and a test."}
            </p>
          )}
          <p>
            {Object.entries(c.stages)
              .map(([k, v]) => topic(k) + " " + shortTime(v))
              .join(" · ")}
          </p>
          <p>Between runs · {clock(c.between)}</p>
          {c.usd != null && (
            <p>
              Reported agent cost · ${c.usd.toFixed(3)} across {c.priced} calls
            </p>
          )}
          <p>{c.causes.map(([k, v]) => topic(k) + " × " + v).join(" · ")}</p>
          {c.shots.length > 0 && (
            <p>{c.shots.map(([k, v]) => k + " × " + v).join(" · ")}</p>
          )}
        </details>
      ))}
    </details>
  )
}
function Regression({ revisions, attempts }) {
  const rules = [
    ...new Map(
      revisions.flatMap((r) => r.lessons || []).map((r) => [r.id, r]),
    ).values(),
  ]
  if (!rules.length) return null
  const titles = {
    draft: "Rejected script repeated",
    cut: "Rejected cut repeated",
    opening: "Rejected opening repeated",
    frames: "Rejected frames repeated",
    mix: "Missing music mix",
    pair: "Continuity between shots",
    sale: "Inconsistent quantities",
    layout: "Caption clearance",
    coverage: "Repeated wide shots",
  }
  const observations = attempts.flatMap((a) =>
    a.stages.flatMap((s) =>
      (s.observations || []).map((o) => ({ ...o, n: a.iteration })),
    ),
  )
  const probes = rules.filter((r) => r.kind === "probe")
  const previous = revisions.at(-1)?.baseline
  const latest = observations.findLast(
    (o) => o.name === "Opening and ending" && o.questions,
  )
  const compared = previous?.questions.flatMap((old) => {
    const current = latest?.questions.find(
      (q) => q.key === old.key && q.question === old.question,
    )
    return current &&
      latest.model === previous.model &&
      (old.key.startsWith("learned_") ||
        ["curiosity", "payoff", "stakes"].includes(old.key))
      ? [{ ...current, prior: old.probability }]
      : []
  })
  const groups = [
    ...new Set(rules.filter((r) => r.kind !== "probe").map((r) => r.kind)),
  ]
  return (
    <details className="analysis learning">
      <summary>
        Feedback checks · {groups.length} code rules · {probes.length} D1
        questions
      </summary>
      {compared?.length > 0 && (
        <details>
          <summary>Opening · Rejected vs #{latest.n} · D1</summary>
          {compared.map((q) => (
            <p key={q.key}>
              {q.question}{" "}
              <b>
                {(100 * q.prior).toFixed(1)}% →{" "}
                {(100 * q.probability).toFixed(1)}%
              </b>
            </p>
          ))}
          <p>
            Batch time · {shortTime(previous.seconds)} →{" "}
            {shortTime(latest.seconds)}
          </p>
        </details>
      )}
      {groups.map((k) => {
        const group = rules.filter((r) => r.kind === k)
        const applied = observations.filter(
          (o) =>
            group.some((r) => o.rules?.includes(r.id)) ||
            (k === "pair" && o.name.startsWith("Do the same weights")) ||
            (k === "sale" && o.name.startsWith("Does the same bead")),
        )
        const controls = (revisions.at(-1)?.controls || []).filter((c) =>
          group.some((r) => r.id === c.id),
        )
        const hits = applied.filter((o) => o.status === "failed")
        return (
          <details key={k}>
            <summary>
              <b data-method="Code">
                {[...new Set(group.map((r) => r.source))].join(" + ")} → Code
              </b>{" "}
              · {titles[k]} · {hits.length} stopped / {applied.length} tested
            </summary>
            {controls.length > 0 && (
              <p>
                Replay · {controls.length} negative controls caught in{" "}
                {shortTime(controls.reduce((sum, c) => sum + c.seconds, 0))} ·
                Code only
              </p>
            )}
            {applied.length > 0 && (
              <p>
                Latest · #{applied.at(-1).n} · {applied.at(-1).status} ·{" "}
                {shortTime(applied.at(-1).seconds)}
              </p>
            )}
            {group.map((r) => (
              <p key={r.id}>{r.reason}</p>
            ))}
          </details>
        )
      })}
      {probes.map((p) => {
        const batch = observations.findLast((o) =>
          o.questions?.some((q) => q.key === "learned_" + p.target),
        )
        const question = batch?.questions.find(
          (q) => q.key === "learned_" + p.target,
        )
        return (
          <details key={p.id}>
            <summary>
              <b data-method="D1">{p.source} → D1</b> · {p.question}
            </summary>
            <p>{p.reason}</p>
            {question && (
              <p>
                #{batch.n} · {(question.probability * 100).toFixed(1)}% yes ·{" "}
                {question.threshold == null ? "Advisory" : question.status} ·
                Batch {shortTime(batch.seconds)}
              </p>
            )}
          </details>
        )
      })}
    </details>
  )
}
function Lifecycle({ state, delivery, live, revisions, verifying }) {
  const names = ["Create", "Verify", "Owner review", "Publish", "Verify links"]
  const index =
    {
      "Preparing review": 1,
      Verified: 1,
      "Awaiting review": 2,
      "Revision paused": 2,
      Rejected: 2,
      Approved: 3,
      Publishing: 3,
      "Verifying links": 4,
      Published: 5,
    }[state] ?? (verifying ? 1 : 0)
  const latest = revisions.at(-1)?.log.at(-1)
  return (
    <section className="lifecycle">
      <ol>
        {names.map((name, i) => (
          <li
            key={name}
            aria-current={index === i ? "step" : undefined}
            data-complete={i < index}
          >
            {i < index ? "✓ " : ""}
            {name}
          </li>
        ))}
      </ol>

      {!live && latest?.status === "running" && <p>{latest.detail}</p>}
      {Object.entries(delivery).map(([name, e]) => (
        <p key={name}>
          {name} ·{" "}
          {e.status === "sharing"
            ? "Share started, confirmation pending"
            : e.status}{" "}
          {e.url && (
            <a href={e.url} target="_blank" rel="noreferrer">
              Open post
            </a>
          )}
        </p>
      ))}
    </section>
  )
}
function TaskGraph({ graph, wall, iteration }) {
  const [pick, setPick] = useState(null)
  const [expanded, setExpanded] = useState(false)
  const focus = (xs) =>
    xs.find((n) => active(n.status)) ||
    xs.find((n) =>
      ["failed", "timeout", "check_failed", "revise", "rejected"].includes(
        n.status,
      ),
    ) ||
    xs.find((n) => n.status === "waiting") ||
    xs.at(-1)
  const selected = pick?.iteration === iteration ? pick.path : []
  let parent = null,
    siblings = graph
  const levels = []
  for (let i = 0; siblings?.length; i++) {
    const n =
      siblings.find((x) => x.id === selected[i]) ||
      siblings.find((x) => x.status === "paused") ||
      (i === 0 &&
        siblings.find(
          (x) =>
            x.id === "review" && !x.waitingOn.length && x.status !== "passed",
        )) ||
      focus(siblings)
    if (!n) break
    levels.push({ siblings, n })
    parent = n
    siblings = n.children
  }
  if (!parent) return null
  const jump = (i, n) => {
    setPick({
      iteration,
      path: [...levels.slice(0, i).map((l) => l.n.id), n.id],
    })
    setExpanded(false)
  }
  const elapsed = (n) =>
    n.start != null &&
    (n.end != null || active(n.status) || n.status === "waiting")
      ? shortTime(Math.max(0, (n.end ?? wall) - n.start))
      : null
  const rows = [
    ...(parent.checks || []),
    ...levels.slice(0, -1).flatMap(({ n }) => n.checks || []),
  ]
  const report = rows.find((r) => r.scores)
  const waiting = levels.flatMap(({ n, siblings }) =>
    n.waitingOn.map((id) => siblings.find((x) => x.id === id)?.label),
  )
  const status = (n) =>
    ({
      pending: "Queued",
      paused: "Paused",
      waiting: n.id === "owner" && n.start ? "Your turn" : "Waiting",
      reused: "Reused",
      revise: "Revise",
      recorded: "Recorded",
      passed: "Passed",
      failed: "Failed",
    })[n.status] || n.status
  const count = (n) =>
    (n.checks?.length || 0) + n.children.reduce((sum, c) => sum + count(c), 0)
  return (
    <section className="taskgraph">
      <header>
        <b>Subtasks · #{iteration}</b>
        <span>{levels.map((l) => l.n.label).join(" / ")}</span>
      </header>
      {levels.map(({ siblings, n }, i) => {
        const tall = siblings.length > 6
        if (tall)
          return (
            <select
              key={i}
              aria-label="Activity"
              value={n.id}
              onChange={(e) =>
                jump(
                  i,
                  siblings.find((x) => x.id === e.target.value),
                )
              }
            >
              {[...siblings].reverse().map((x) => (
                <option key={x.id} value={x.id}>
                  {x.start ? stamp(x.start) + " · " : ""}
                  {x.label} · {status(x)}
                </option>
              ))}
            </select>
          )
        const cols = Array.from(
          { length: 1 + Math.max(...siblings.map((x) => x.rank)) },
          (_, rank) => siblings.filter((x) => x.rank === rank),
        )
        const pos = (x) => [
          ((x.rank + 0.5) * 100) / cols.length,
          ((cols[x.rank].indexOf(x) + 0.5) * 100) / cols[x.rank].length,
        ]
        return (
          <div className={"graphwrap level" + i} key={i}>
            <div className="graphrow" style={{ minWidth: cols.length * 154 }}>
              <svg
                viewBox="0 0 100 100"
                preserveAspectRatio="none"
                aria-hidden="true"
              >
                {siblings.flatMap((x) =>
                  x.needs.map((id) => {
                    const [sx, sy] = pos(siblings.find((k) => k.id === id)),
                      [ex, ey] = pos(x)
                    const mx = (sx + ex) / 2
                    return (
                      <path
                        key={id + x.id}
                        d={
                          ex - sx > 110 / cols.length
                            ? "M" + sx + " " + sy + " V2 H" + ex + " V" + ey
                            : "M" +
                              sx +
                              " " +
                              sy +
                              " H" +
                              mx +
                              " V" +
                              ey +
                              " H" +
                              ex
                        }
                        fill="none"
                        stroke={n === x ? "#455dde" : "#aebdd0"}
                        strokeWidth="1.5"
                        vectorEffect="non-scaling-stroke"
                      />
                    )
                  }),
                )}
              </svg>
              {cols.map((col, j) => (
                <div key={j}>
                  {col.map((x) => (
                    <button
                      key={x.id}
                      data-state={x.status}
                      aria-pressed={x === n}
                      onClick={() => jump(i, x)}
                    >
                      <strong>{x.label}</strong>
                      <small>
                        {status(x)}
                        {elapsed(x)
                          ? " · " + elapsed(x)
                          : count(x)
                            ? " · " + count(x) + " checks"
                            : ""}
                      </small>
                    </button>
                  ))}
                </div>
              ))}
            </div>
          </div>
        )
      })}
      <div className="nodebody">
        {waiting.length > 0 && (
          <b>Waiting for {[...new Set(waiting)].join(" and ")}</b>
        )}
        {parent.source && <p>Verified in #{parent.source} · unchanged file</p>}
        {active(parent.status) && parent.estimate > 0 && (
          <p>Estimated finish · {stamp(parent.start + parent.estimate)} IST</p>
        )}
        {parent.id === "owner" && parent.start && !parent.decision && (
          <a href="#checkpoint">Review this cut</a>
        )}
        {parent.decision && (
          <p>
            {parent.decision.action} · {clock(parent.decision.at)} ·{" "}
            {stamp(parent.decision.time)} IST · {parent.decision.note}
          </p>
        )}
        {report && (
          <div className="rubric">
            {report.scores.map((x) => (
              <details key={x.id} data-status={x.status}>
                <summary>
                  {x.name} <b>{x.score}/4</b>
                </summary>
                <p>
                  {clock(x.at)} · Minimum {x.minimum}/4 · {x.evidence}
                </p>
              </details>
            ))}
          </div>
        )}
        {parent.reason && (
          <p className="fault">
            {parent.reason
              .replace(
                /^.*?(?:Revise before human review\. |LOOPBACK\[\w+\] )/,
                "",
              )
              .replace(/^BLOCKED: Revise before human review. /, "")}
          </p>
        )}
        {parent.listening && <p>{parent.listening}</p>}
        {parent.evidence && (
          <details open={!rows.length}>
            <summary>Evidence</summary>
            <pre>{show(parent.evidence)}</pre>
          </details>
        )}
        {rows.length > 0 && (
          <details
            key={iteration + parent.id}
            open={expanded}
            onToggle={(e) => setExpanded(e.currentTarget.open)}
          >
            <summary>
              {rows.length} checks ·{" "}
              {["Code", "D1", "Agent", "Human"]
                .map((m) => [m, rows.filter((r) => r.method === m).length])
                .filter((x) => x[1])
                .map(([m, k]) => m + " " + k)
                .join(" · ")}
            </summary>
            {rows.map((c, k) => (
              <details key={c.id}>
                <summary>
                  <b data-method={c.method}>{c.method}</b> · {checkName(c)} ·{" "}
                  {c.status} ·{" "}
                  {shortTime(
                    c.status === "running" ? wall - c.start : c.seconds,
                  )}
                </summary>
                <Reading
                  row={{
                    ...c,
                    n: parent.source || iteration,
                    stepLabel: parent.label,
                  }}
                  wall={wall}
                />
              </details>
            ))}
          </details>
        )}
      </div>
    </section>
  )
}

function Board({ data }) {
  const [wall, setWall] = useState(Date.now() / 1000)
  React.useEffect(() => {
    const t = setInterval(() => setWall(Date.now() / 1000), 250)
    return () => clearInterval(t)
  }, [])
  const { board } = data
  if (!board) return <Run {...data} />
  return (
    <>
      <section className="portfolio" aria-label="Tracked tasks">
        <header>
          <b>Task Console</b>
          {board.pulse ? (
            <details className="pulse">
              <summary
                data-ok={board.pulse.healthy && wall - board.pulse.checked < 3}
              >
                {wall - board.pulse.checked >= 3
                  ? "Delayed"
                  : board.pulse.healthy
                    ? "Live"
                    : "Check feeds"}{" "}
                · {board.pulse.feeds} tasks · {stamp(board.pulse.checked)} IST
              </summary>
              <div>
                Checks every second · {board.pulse.scans} scans ·{" "}
                {board.pulse.missed} missed · {board.pulse.errors} errors · Last
                scan {board.pulse.scanMs} ms
                {board.pulse.unavailable.length > 0 && (
                  <b> · Unavailable {board.pulse.unavailable.join(", ")}</b>
                )}
              </div>
            </details>
          ) : (
            <span>{board.cards.length} tasks</span>
          )}
        </header>
        <div>
          {board.cards.map((c) => {
            const moving = c.remaining != null || c.session?.active
            const delta = Math.max(0, wall - c.now)
            const done = [
              "Published",
              "Rejected",
              "Verified",
              "Session ended",
              "Completed",
            ].includes(c.state)
            const left = c.remaining - delta
            const elapsed = c.elapsed + (done ? 0 : delta)
            return (
              <a
                key={c.id}
                href={"#task=" + c.id}
                aria-current={c.id === board.selected ? "page" : undefined}
                data-live={moving}
              >
                <strong>{c.label}</strong>
                <small>{c.stage?.length ? c.stage.join(" + ") : c.state}</small>
                {c.session ? (
                  <>
                    <div
                      className={
                        c.session.active ? "activityPulse" : "activityStop"
                      }
                    />
                    <footer>
                      <time>
                        {clock(
                          (c.session.active ? wall : c.session.end) -
                            c.session.start,
                        )}
                      </time>
                      <span>{c.session.active ? "Working" : "Ended"}</span>
                    </footer>
                  </>
                ) : (
                  c.total > 0 && (
                    <>
                      <div className="stripes">
                        {Array.from({ length: c.total }, (_, i) => (
                          <i key={i} data-status={c.phases[i]} />
                        ))}
                      </div>
                      <footer>
                        <time>
                          {elapsed >= 3600
                            ? Math.floor(elapsed / 3600) +
                              ":" +
                              clock(elapsed % 3600).padStart(5, "0")
                            : clock(elapsed)}
                        </time>
                        <span>
                          {moving
                            ? left > 0
                              ? "ETA " + stamp(c.now + c.remaining)
                              : "Over estimate"
                            : "Iteration " + c.iteration}
                        </span>
                      </footer>
                    </>
                  )
                )}
              </a>
            )
          })}
        </div>
      </section>
      {data.task ? (
        <Run key={board.selected} {...data} />
      ) : (
        <h1>Feed unavailable</h1>
      )}
    </>
  )
}

function Definition({ policies, taskType, instanceKey, task, board, rows }) {
  const [chosen, choose] = useState(0)
  const entry = policies[chosen - 1] || policies.at(-1)
  const policy = entry?.policy
  const name = policy?.base.task || taskType || "Unspecified"
  const rules = policy ? [...policy.base.checks, ...policy.local] : []
  const siblings =
    board?.cards.filter((c) => c.taskType === name && c.id !== instanceKey) ||
    []
  return (
    <details className="definition">
      <summary>
        <span>
          Task <b>{name}</b>
        </span>
        <code>
          {policy ? policy.version.slice(0, 8) : "Version unrecorded"}
        </code>
        <span>
          Instance <b>{instanceKey || task.id}</b>
        </span>
        <span>
          Iteration <b>#{entry?.number || task.iterations}</b>
        </span>
      </summary>
      <div>
        <header>
          <b>{policy ? "Pinned checks" : "Recorded stages"}</b>
          <select
            aria-label="Definition iteration"
            value={chosen}
            onChange={(e) => choose(Number(e.target.value))}
          >
            <option value="0">Latest iteration</option>
            {policies
              .map((e) => (
                <option key={e.number} value={e.number}>
                  #{e.number} · {e.policy?.version.slice(0, 8) || "Unversioned"}
                </option>
              ))
              .reverse()}
          </select>
        </header>
        {policy ? (
          <>
            {policy.finding && <p>{policy.finding}</p>}
            {policy.reason && <p>{policy.reason}</p>}
            {rules.map((r) => (
              <div className="ruleline" key={r.id}>
                <span>
                  {policy.local.includes(r) ? "Instance" : "Task"} · {r.step}
                </span>
                <strong>{r.question}</strong>
                <span>
                  {r.metric} {r.op === "max" ? "≤" : "≥"} {r.value}
                </span>
                <b>{entry.results[r.id] ?? "Pending"}</b>
              </div>
            ))}
            <details>
              <summary>Definition changes · {entry.changes.length}</summary>
              {entry.changes.map(({ scope, sign, rule: r }) => (
                <p key={scope + sign + r.id}>
                  {sign} {scope} · {r.question} · {r.metric}{" "}
                  {r.op === "max" ? "≤" : "≥"} {r.value}
                </p>
              ))}
              <code>Instance ID · {policy.instance}</code>
            </details>
          </>
        ) : (
          <>
            <p>
              {entry?.stages?.join(" → ") ||
                rows.map((r) => r.name).join(" · ")}
            </p>
            <p>No pinned checks in this iteration’s event log.</p>
          </>
        )}
        {siblings.map((c) => (
          <a key={c.id} href={"#task=" + c.id}>
            Other instance · {c.label} ↗
          </a>
        ))}
      </div>
    </details>
  )
}

function Inbox({ inbox, session, instanceKey, task, wall }) {
  const saved = "feedback:" + instanceKey
  const batchKey = saved + ":moments"
  const [moments, update] = useState(() =>
    JSON.parse(localStorage.getItem(batchKey) || "[]"),
  )
  const saveMoments = (items) => {
    localStorage.setItem(batchKey, JSON.stringify(items))
    update(items)
  }
  const [draft, setDraft] = useState(() => localStorage.getItem(saved) || "")
  function set(value) {
    localStorage.setItem(saved, value)
    setDraft(value)
  }
  const [anchor, chooseAnchor] = useState(() =>
    JSON.parse(localStorage.getItem(saved + ":anchor") || "null"),
  )
  const [mode, setMode] = useState(
    () => anchor?.kind || (inbox?.ui ? "ui" : "code"),
  )
  function onAnchor(value) {
    localStorage.setItem(saved + ":anchor", JSON.stringify(value))
    chooseAnchor(value)
    if (value) mark(null)
  }
  const [target, bind] = useState(
    () => localStorage.getItem(saved + ":token") || inbox?.token,
  )
  const staleCode =
    anchor?.kind === "code" &&
    !inbox?.sources?.some(
      (s) => s.name === anchor.name && s.hash === anchor.hash,
    )
  const changed = Boolean((draft || moments.length) && target !== inbox?.token)
  const markKey = saved + ":mark:" + inbox?.media?.hash
  const [at, setAt] = useState(() =>
    JSON.parse(localStorage.getItem(markKey) || "null"),
  )
  const mark = (t) => {
    setAt(t)
    localStorage.setItem(markKey, JSON.stringify(t))
  }
  const editor = useRef(null)
  const [busy, lock] = useState(false)
  const [status, show] = useState("")
  const player = useRef(null)
  const [id, renew] = useState(() => crypto.randomUUID())
  const last = session?.updates?.at(-1)
  const latest = inbox?.notes[0]
  if (!inbox) return null
  const timed = at != null && draft.trim()
  const amount = moments.length + (draft.trim() ? 1 : 0)
  const batch = timed ? [...moments, { at, text: draft.trim() }] : moments
  function stage() {
    saveMoments(batch)
    set("")
    mark(null)
  }
  async function send() {
    lock(true)
    try {
      const r = await fetch("/feedback", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          task: instanceKey,
          id,
          token: inbox.token,
          note: timed ? "" : draft,
          moments: batch,
          anchor,
          at: null,
        }),
      })
      const result = await r.json()
      if (!r.ok) throw Error(result.error)
      show(result.status)
      renew(crypto.randomUUID())
      onAnchor(null)
      localStorage.removeItem(saved + ":token")
      saveMoments([])
      set("")
      mark(null)
      await sync()
    } catch (e) {
      show(e.message)
    } finally {
      lock(false)
    }
  }
  return (
    <section className="inbox">
      {last && !task.recordedState && (
        <details open={Boolean(task.recordedState)}>
          <summary>
            {session.active ? "Session active" : "Last session update"} ·{" "}
            {stamp(last.time)} IST
          </summary>
          <p>{last.text}</p>
        </details>
      )}
      <details className="compose" open>
        <summary>
          {inbox.media ? "Review · " + inbox.media.name : "Send feedback"}
        </summary>
        {inbox.ui && (
          <div className="reviewModes">
            {["ui", "code"]
              .filter((m) => m === "ui" || inbox.sources?.length)
              .map((m) => (
                <button
                  key={m}
                  type="button"
                  aria-pressed={mode === m}
                  onClick={() => {
                    if (mode !== m) {
                      setMode(m)
                      onAnchor(null)
                    }
                  }}
                >
                  {m === "ui" ? "Interface" : "Code"}
                </button>
              ))}
          </div>
        )}
        <div className="feedbackform">
          {inbox.media && (
            <VideoReview
              {...{
                instanceKey,
                player,
                at,
                mark,
                notes: changed
                  ? inbox.notes
                  : [
                      ...inbox.notes,
                      ...moments.map((m, i) => ({
                        ...m,
                        hash: inbox.media.hash,
                        id: "draft" + i,
                      })),
                    ],
                media: inbox.media,
              }}
              focus={() => editor.current?.focus()}
            />
          )}
          {mode === "code" && inbox.sources?.length > 0 && (
            <CodeReview
              sources={inbox.sources}
              anchor={anchor}
              onAnchor={onAnchor}
              notes={inbox.notes}
            />
          )}
          <form
            onSubmit={(e) => {
              e.preventDefault()
              send()
            }}
          >
            {inbox.ui && mode === "ui" && (
              <UiReview
                anchor={anchor}
                notes={inbox.notes}
                onAnchor={(x) => {
                  onAnchor(x)
                  if (x) requestAnimationFrame(() => editor.current?.focus())
                }}
              />
            )}
            {anchor?.kind === "ui" && (
              <header>
                <span>
                  {anchor.width} × {anchor.height} ·{" "}
                  {Math.round(100 * anchor.x)}%, {Math.round(100 * anchor.y)}%
                </span>
                <button
                  type="button"
                  className="clearTime"
                  onClick={() => onAnchor(null)}
                >
                  Clear pin
                </button>
              </header>
            )}
            {inbox.media && (
              <header>
                <b>{at == null ? "Whole video" : "At " + clock(at)}</b>
                {at != null && (
                  <button
                    className="clearTime"
                    type="button"
                    onClick={() => mark(null)}
                  >
                    Clear time
                  </button>
                )}
              </header>
            )}
            {anchor?.kind === "code" && (
              <header>
                <b>
                  {anchor.name} · L{anchor.start}–{anchor.end}
                </b>
                <button
                  className="clearTime"
                  type="button"
                  onClick={() => onAnchor(null)}
                >
                  Clear
                </button>
              </header>
            )}
            {staleCode && (
              <p role="alert">File changed. Select the lines again.</p>
            )}
            {moments.length > 0 && (
              <div className="draftMoments">
                {moments.map((m, i) => (
                  <div key={i}>
                    <button
                      disabled={changed}
                      type="button"
                      onClick={() => {
                        player.current.pause()
                        player.current.currentTime = m.at
                      }}
                    >
                      {clock(m.at)}
                    </button>
                    <span>{m.text}</span>
                    <button
                      type="button"
                      aria-label={"Remove comment " + (i + 1)}
                      onClick={() =>
                        saveMoments(moments.filter((_, j) => j !== i))
                      }
                    >
                      ×
                    </button>
                  </div>
                ))}
              </div>
            )}
            <textarea
              ref={editor}
              aria-label="Task feedback"
              disabled={busy}
              maxLength={2400}
              value={draft}
              placeholder="What should change?"
              onChange={(e) => {
                if (!draft && !moments.length) {
                  bind(inbox.token)
                  localStorage.setItem(saved + ":token", inbox.token)
                }
                set(e.target.value)
              }}
            />
            <div>
              {timed && (
                <button
                  className="clearTime"
                  type="button"
                  disabled={busy || changed || amount > 100}
                  onClick={stage}
                >
                  Add comment
                </button>
              )}
              <button
                type="submit"
                disabled={
                  busy || !amount || changed || staleCode || amount > 100
                }
              >
                {busy
                  ? "Sending…"
                  : amount > 1
                    ? "Send " + amount + " comments"
                    : "Send to task session"}
              </button>
            </div>
            {changed && (
              <button
                type="button"
                onClick={() => {
                  bind(inbox.token)
                  localStorage.setItem(saved + ":token", inbox.token)
                }}
              >
                Use draft on current version
              </button>
            )}
            <output>{status}</output>
          </form>
        </div>
      </details>
      {latest && (
        <div className="findings">
          <header>
            <b>
              Feedback{" "}
              {task.openFindings > 0 ? "· " + task.openFindings + " open" : ""}
            </b>
            <small>
              {latest.source} · {stamp(latest.time)} IST
            </small>
          </header>
          {inbox.notes.map((n, i) => (
            <details key={n.id} open={i === 0}>
              <summary>
                {n.iteration ? "Iteration #" + n.iteration : "Task"}
                {n.at != null ? " · " + clock(n.at) : ""} ·{" "}
                {n.delivery || "Chat"} ·{" "}
                {(n.text || n.moments?.[0]?.text || "").slice(0, 65)}
                {n.text.length > 65 ? "…" : ""}
              </summary>
              {n.anchor?.kind === "ui" && (
                <code>
                  {n.anchor.label} · {n.anchor.width} × {n.anchor.height}
                </code>
              )}
              {n.anchor?.kind === "code" && (
                <code>
                  {n.anchor.name} · L{n.anchor.start}–{n.anchor.end} ·{" "}
                  {n.anchor.hash.slice(0, 8)}
                </code>
              )}
              {n.filename && <small>{n.filename}</small>}
              <p>{n.text}</p>
              {n.findings.map((f) => (
                <div key={f.id}>
                  <b>{f.passed ? "✓" : "○"}</b>{" "}
                  {f.at != null ? clock(f.at) + " · " : ""}
                  {f.text}
                  {f.evidence && (
                    <p>
                      {f.method} · {f.evidence}
                    </p>
                  )}
                </div>
              ))}
            </details>
          ))}
        </div>
      )}
    </section>
  )
}

function Run({
  session,
  inbox,
  taskType,
  instanceKey,
  policies = [],
  board,
  graph = [],
  cycles = [],
  delivery = {},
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
    if (
      [
        "Published",
        "Rejected",
        "Completed",
        "Verified",
        "Session ended",
      ].includes(task.state)
    )
      return
    const since = performance.now()
    const id = setInterval(
      () => tick(now + (performance.now() - since) / 1000),
      200,
    )
    return () => clearInterval(id)
  }, [now, task.state])
  const ended = [
    "Published",
    "Rejected",
    "Completed",
    "Verified",
    "Session ended",
  ].includes(task.state)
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
  const calls = [
    ...attempts.flatMap((a) => a.stages.flatMap((s) => s.observations || [])),
    ...revisions.flatMap((r) => r.usage || []),
    ...revisions.flatMap((r) => (r.previews || []).flatMap((p) => p.checks)),
  ].filter((e) => e.method === "Agent" && e.usd != null)
  const failed = last.stages.findLast((s) =>
    ["timeout", "failed", "check_failed"].includes(s.status),
  )
  return (
    <section className="dashboard">
      {!board && (
        <nav>
          <b>Task Console</b>
          <em className={live ? "live" : ""}>{task.state}</em>
        </nav>
      )}
      <h1>{title}</h1>
      {task.recordedState && (
        <section className="overview currentWork">
          <header>
            <b>{session.active ? "Working" : "Session ended"}</b>
            <span className="elapsed">
              {duration((session.active ? wall : session.end) - session.start)}
            </span>
          </header>
          {session.active && (
            <div
              className="activityPulse"
              role="progressbar"
              aria-label="Session running"
            />
          )}
          {session.updates?.length > 0 && (
            <>
              <p>{session.updates.at(-1).text}</p>
              <details>
                <summary>
                  Activity · updated {stamp(session.updates.at(-1).time)} IST
                </summary>
                {session.updates
                  .slice(0, -1)
                  .reverse()
                  .map((x) => (
                    <p key={x.time}>
                      <time>{stamp(x.time)}</time> {x.text}
                    </p>
                  ))}
              </details>
            </>
          )}
        </section>
      )}
      <Inbox
        key={inbox?.token}
        {...{ inbox, session, instanceKey, task, wall }}
      />
      <History task={task} n={last.iteration}>
        <Definition
          {...{ policies, taskType, instanceKey, task, board, rows }}
        />
        {!task.recordedState && (
          <section className="overview">
            <header>
              <b>
                {live
                  ? names[current?.name] ||
                    rows
                      .filter((r) => active(r.status))
                      .map((r) => r.name)
                      .join(" + ") ||
                    "Running"
                  : failed && task.state === "Needs attention"
                    ? last.failure
                      ? last.failure.method + " failed · " + last.failure.reason
                      : "Stopped at " + (names[failed.name] || failed.name)
                    : task.state}
              </b>
              {live && (
                <span className="eta">
                  {left
                    ? "ETA " + stamp(wall + left) + " IST"
                    : "Over estimate"}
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
        )}
        {!task.recordedState &&
          rows.some((r) => r.name === "visual-review") && (
            <Lifecycle
              state={task.state}
              delivery={delivery}
              verifying={
                current?.name === "visual-review" ||
                current?.status === "verifying" ||
                (!live && failed?.name === "visual-review")
              }
              live={live}
              revisions={revisions}
            />
          )}
        <TaskGraph graph={graph} wall={wall} iteration={last.iteration} />
        <Analysis cycles={cycles} revisions={revisions} />
        <Regression revisions={revisions} attempts={attempts} />
        <Explorer
          attempts={attempts}
          decisions={decisions}
          revisions={revisions}
          wall={wall}
          total={total}
        />
        <details className="analysis">
          <summary>Performance & stage outcomes</summary>
          {calls.length > 0 && (
            <p>
              Estimated agent cost · $
              {calls.reduce((n, r) => n + r.usd, 0).toFixed(3)} across{" "}
              {calls.length} calls with reported costs
            </p>
          )}
          <p>
            {task.renders} renders · {task.retries} retries · {task.reused}{" "}
            reused steps · {task.verified} verified iterations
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
            <ReviewHistory attempts={attempts} />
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
                <details>
                  <summary>Revision events</summary>
                  {r.log.map((e) => (
                    <p key={e.time}>
                      <code>{stamp(e.time)}</code> {e.stage} · {e.detail}
                    </p>
                  ))}
                </details>
              </section>
            ))}
          </details>
        )}
      </History>
    </section>
  )
}
function History({ task, n, children }) {
  return task.recordedState ? (
    <details className="previous">
      <summary>Previous work · through iteration #{n}</summary>
      {children}
    </details>
  ) : (
    children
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
  React.useEffect(() => {
    if (location.hash === "#checkpoint")
      video.current?.closest("article")?.scrollIntoView()
  }, [version])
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
  const locked = Object.values(review.delivery || {}).some(
    (e) => e.status !== "approved",
  )
  return (
    <article id="checkpoint">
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
                disabled={locked}
                checked={locked ? !!review.delivery[k] : targets.includes(k)}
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
        {!locked && (
          <>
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
          </>
        )}
        {error && <p role="alert">{error}</p>}
        <details>
          <summary>Visual evidence</summary>
          {Object.entries(criteria).map(([k, c]) => (
            <p key={k}>
              <button
                className="evidenceLink"
                type="button"
                onClick={() => {
                  video.current.pause()
                  video.current.currentTime = c.at
                }}
              >
                {k} {c.score}/4 · {c.at}s
              </button>{" "}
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
    widget("Run", (data) => <Board data={data} />),
    widget("Review", (data) =>
      data ? <Review key={data.version} review={data} /> : null,
    ),
  ],
  [],
)
const processor = new MessageProcessor([catalog])
const root = createRoot(document.querySelector("main"))
let installed = false
let newest = 0,
  build = null
async function sync() {
  const generation = ++newest
  try {
    const route = location.hash
    const id = route.match(/^#task=([a-z0-9_-]+)$/)?.[1]
    const r = await fetch(id ? "/messages?task=" + id : "/messages")
    if (!r.ok) throw Error("Offline")
    const messages = await r.json()
    if (location.hash !== route || generation !== newest) return
    const revision = r.headers.get("X-Console-Build")
    if (!build) build = revision
    if (revision && revision !== build && messages[2]?.updateDataModel) {
      const data = JSON.parse(messages[2].updateDataModel.value.payload)
      if (
        data.board &&
        !document.querySelector("textarea:focus,.ui-pin-layer") &&
        ![...document.querySelectorAll("video")].some(
          (v) => !v.paused || v.currentTime > 0,
        )
      ) {
        location.reload()
        return
      }
    }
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
    if (generation !== newest) return
    console.error(e)
    document.body.classList.add("offline")
  }
}
async function poll() {
  const started = performance.now()
  await sync()
  setTimeout(poll, Math.max(0, 1000 - (performance.now() - started)))
}
poll()

window.addEventListener("hashchange", sync)
