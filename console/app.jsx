import { ToggleGroup, ToggleGroupItem } from "./controls"
import { ChevronDown, ChevronRight, ListFilter, Timer } from "lucide-react"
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
function Proof({ s, total }) {
  return (
    <section className="proof">
      <b>
        {s.check ? "V" + s.check + " · " : ""}
        {names[s.name] || s.name} · Attempt {s.attempt} · {s.status}
      </b>
      <small>
        {fmt(total(s))} total {s.work != null && " · Do " + fmt(s.work)}{" "}
        {s.verify != null && " · Verify " + fmt(s.verify)}{" "}
        {s.source && " · Reused from #" + s.source}{" "}
        {s.child_cpu_s != null && " · Local CPU " + fmt(s.child_cpu_s)}{" "}
        {s.bytes != null && " · " + s.bytes.toLocaleString() + " bytes"}
      </small>
      {s.sha256 && <code>SHA-256 {s.sha256}</code>}
      <pre>{s.reason || show(s.evidence)}</pre>
    </section>
  )
}
function Criteria({ agents }) {
  const scores = new Map()
  for (const s of agents) {
    if (s.name !== "visual-review") continue
    let values = {}
    try {
      values = JSON.parse(s.evidence)
    } catch {
      for (const [, key, score] of (s.reason || "").matchAll(
        /(hook|specificity|composition|progression) ([0-4])\/4 at/g,
      ))
        values[key] = Number(score)
    }
    for (const [key, score] of Object.entries(values || {})) {
      if (!Number.isFinite(score)) continue
      if (!scores.has(key)) scores.set(key, [])
      scores.get(key).push({ ...s, score })
    }
  }
  return (
    <>
      {[...scores].map(([key, items]) => (
        <details key={key}>
          <summary>
            <b>{key}</b> · {items.length} recorded scores ·{" "}
            {items.filter((s) => s.score < 3).length} below 3/4
          </summary>
          {items.map((s) => (
            <p key={s.check}>
              V{s.check} · #{s.n} · {s.score}/4
            </p>
          ))}
        </details>
      ))}
    </>
  )
}
function Audit({ attempts, total, revisions, decisions }) {
  const [tab, select] = useState("")
  const stages = attempts.flatMap((a) =>
    a.stages.map((s) => ({ ...s, n: a.iteration })),
  )
  const checks = stages.filter((s) => s.check)
  const failures = checks.filter((s) => !done(s.status))
  const work = stages.filter((s) => s.work != null)
  const agents = checks.filter((s) => s.agent)
  const comparisons = revisions.flatMap((r, i) =>
    r.log.flatMap((e, j) => {
      if (e.stage !== "Comparison") return []
      const start = r.log
        .slice(0, j)
        .reverse()
        .find(
          (x) => x.stage === "Improve create-video" && x.status === "running",
        )
      return [
        { ...e, revision: i + 1, seconds: start ? e.time - start.time : null },
      ]
    }),
  )
  const times = attempts
    .filter((a) => a.end != null && a.status !== "Interrupted")
    .map(total)
  const tabs = [
    ["Code", checks.length],
    ["D1", null],
    ["Agent", agents.length + comparisons.length],
    ["Human", decisions.length],
    ["Speed", fmt(quantile(times, 0.5))],
  ]
  const list = tab === "Code" ? checks : tab === "Agent" ? agents : []
  return (
    <section className="audit">
      <div className="strip">
        <div className="cycle">
          <b>Do {work.length}</b>
          <span>⟶</span>
          <b>Verify {checks.length}</b>
          <small>↶ {failures.length} failed checks</small>
        </div>
        {tabs.map(([label, count]) => (
          <button
            key={label}
            aria-expanded={tab === label}
            onClick={() => select(tab === label ? "" : label)}
          >
            {label === "Speed" ? "Median run" : label}
            <strong>{count ?? "—"}</strong>
            {label !== "Speed" && (
              <i
                style={{
                  width:
                    (100 * (count || 0)) /
                      Math.max(1, ...tabs.slice(0, 4).map((t) => t[1])) +
                    "%",
                }}
              />
            )}
          </button>
        ))}
      </div>
      {tab && (
        <div className="drawerBody">
          {tab === "Speed" && (
            <>
              <b>
                {times.length} completed iterations · P50{" "}
                {fmt(quantile(times, 0.5))} · P95 {fmt(quantile(times, 0.95))}
              </b>
              <table>
                <thead>
                  <tr>
                    {[
                      "Step",
                      "Runs",
                      "Do P50",
                      "Verify P50",
                      "Total P95",
                      "Total",
                    ].map((x) => (
                      <th key={x}>{x}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {[...new Set(stages.map((s) => s.name))].map((name) => {
                    const ss = work.filter((s) => s.name === name)
                    const vs = checks.filter((s) => s.name === name)
                    return (
                      <tr key={name}>
                        <td>{names[name] || name}</td>
                        <td>{ss.length}</td>
                        <td>
                          {fmt(
                            quantile(
                              ss.map((s) => s.work),
                              0.5,
                            ),
                          )}
                        </td>
                        <td>
                          {fmt(
                            quantile(
                              vs.map((s) => s.verify),
                              0.5,
                            ),
                          )}{" "}
                          × {vs.length}
                        </td>
                        <td>{fmt(quantile(ss.map(total), 0.95))}</td>
                        <td>{fmt(ss.reduce((n, s) => n + total(s), 0))}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
              <table>
                <thead>
                  <tr>
                    {[
                      "Revision",
                      "Iterations",
                      "Checks",
                      "Failed checks",
                      "Median",
                      "Runner time",
                    ].map((h) => (
                      <th key={h}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {[...new Set(attempts.map((a) => a.revision))].map((r) => {
                    const group = attempts.filter(
                      (a) =>
                        a.revision === r &&
                        a.end != null &&
                        a.status !== "Interrupted",
                    )
                    const results = group.flatMap((a) =>
                      a.stages.filter((s) => s.check),
                    )
                    return (
                      <tr key={r}>
                        <td>{r || "Original"}</td>
                        <td>{group.length}</td>
                        <td>{results.length}</td>
                        <td>{results.filter((s) => !done(s.status)).length}</td>
                        <td>{fmt(quantile(group.map(total), 0.5))}</td>
                        <td>{fmt(group.reduce((n, a) => n + total(a), 0))}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </>
          )}
          {tab === "D1" && "No D1 results recorded."}
          {tab === "Human" &&
            decisions.map((d, i) => {
              const run = attempts.findLast(
                (a) =>
                  a.end <= d.time &&
                  a.status === "Verified" &&
                  a.stages.some(
                    (s) => s.name === "render" && s.sha256 === d.sha256,
                  ),
              )
              return (
                <section className="proof" key={d.time}>
                  <b>
                    H{i + 1} · {d.action} · {stamp(d.time)} IST · {clock(d.at)}
                  </b>
                  {run && (
                    <small>
                      #{run.iteration} · {fmt(d.time - run.end)} from
                      verification to decision
                    </small>
                  )}
                  <p>{d.note}</p>
                  <code>{d.sha256}</code>
                </section>
              )
            })}
          {tab === "Agent" && (
            <>
              <b>
                {agents.length} reviews within checks · {comparisons.length}{" "}
                opening comparisons
              </b>
              <Criteria agents={agents} />
              {comparisons.map((e, i) => (
                <details key={e.time}>
                  <summary>
                    Comparison {i + 1} · Revision {e.revision} ·{" "}
                    {fmt(e.seconds)}
                  </summary>
                  {e.detail}
                </details>
              ))}
            </>
          )}
          {tab === "Code" && (
            <b>
              {checks.length - failures.length} passed · {failures.length}{" "}
              failed · {work.filter((s) => !s.check).length} stopped before
              verification
            </b>
          )}
          {list.length > 0 && (
            <div className="counts">
              {[...new Set(list.map((s) => s.name))].map((name) => {
                const group = list.filter((s) => s.name === name)
                return (
                  <div key={name}>
                    {names[name] || name} <b>{group.length}</b>
                    <small>
                      {group.filter((s) => !done(s.status)).length} failed
                    </small>
                  </div>
                )
              })}
            </div>
          )}
          {[...list].reverse().map((s) => (
            <details key={s.check}>
              <summary>
                V{s.check} · #{s.n} ·{" "}
                {tab === "Agent" ? s.agent : names[s.name] || s.name} ·{" "}
                {s.status} {tab === "Code" && " · " + fmt(s.verify)}
              </summary>
              <Proof s={s} total={total} />
            </details>
          ))}
        </div>
      )}
    </section>
  )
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

function Funnel({ attempts, decisions, revisions, total }) {
  const [scope, filter] = useState("all")
  const [choice, pick] = useState(null)
  const cohort = attempts.filter(
    (a) => scope === "all" || String(a.revision) === scope,
  )
  const linked = new Map()
  for (const d of decisions) {
    const a = attempts.findLast(
      (a) =>
        a.status === "Verified" &&
        a.end <= d.time &&
        a.stages.some((s) => s.name === "render" && s.sha256 === d.sha256),
    )
    if (a) linked.set(a, d)
  }
  let incoming = cohort
  const gates = Object.entries(names).map(([key, label]) => {
    const entered = incoming
    const stages = entered.flatMap((a) =>
      a.stages
        .filter((s) => s.name === key)
        .map((s) => ({ ...s, n: a.iteration })),
    )
    incoming = entered.filter(
      (a) =>
        a.stages.some((s) => s.name === key && done(s.status)) &&
        (key !== "visual-review" || a.status === "Verified"),
    )
    return {
      key,
      label,
      entered,
      out: incoming,
      stages,
      loss: entered.filter((a) => a.end && !incoming.includes(a)),
    }
  })
  const reviews = incoming.filter((a) => linked.has(a))
  gates.push(
    {
      key: "owner",
      label: "Owner review",
      entered: incoming,
      out: reviews,
      loss: [],
      stages: [],
    },
    {
      key: "approved",
      label: "Approved",
      entered: reviews,
      out: reviews.filter((a) => linked.get(a).action === "approve"),
      loss: reviews.filter((a) => linked.get(a).action !== "approve"),
      stages: [],
    },
  )
  const selected =
    gates.find((g) => g.key === choice) ||
    gates.reduce((a, b) => (a.loss.length >= b.loss.length ? a : b))
  const { entered, out, stages, loss } = selected
  const checks = stages.filter((s) => s.check)
  const pct = (n) => (100 * n) / Math.max(1, cohort.length)
  const median = (field) =>
    fmt(
      quantile(
        stages.map((s) => s[field]),
        0.5,
      ),
    )
  return (
    <section className="funnel">
      <header>
        <h2>
          <ListFilter size={18} />
          Iteration funnel
        </h2>
        <ToggleGroup
          type="single"
          aria-label="Revision"
          value={scope}
          onValueChange={(v) => {
            if (v) {
              filter(v)
              pick(null)
            }
          }}
        >
          {["all", "0", ...revisions.map((_, i) => String(i + 1))].map((k) => (
            <ToggleGroupItem key={k} value={k}>
              {k === "all" ? "All" : k === "0" ? "Original" : "R" + k}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      </header>
      <div className="flow">
        <div>
          <div className="flowStart">
            <b>{cohort.length} started</b>
            <span>
              {cohort.filter((a) => a.status === "Verified").length} verified
            </span>
          </div>
          {gates.map((g, i) => {
            const x = (100 - pct(g.entered.length)) / 2,
              y = (100 - pct(g.out.length)) / 2
            const pending = g.entered.length - g.out.length - g.loss.length
            return (
              <button
                className="gate"
                key={g.key}
                aria-pressed={g === selected}
                onClick={() => pick(g.key)}
              >
                <span>{g.label}</span>
                <i
                  style={{
                    clipPath:
                      "polygon(" +
                      x +
                      "% 0," +
                      (100 - x) +
                      "% 0," +
                      (100 - y) +
                      "% 100%," +
                      y +
                      "% 100%)",
                    background: [
                      "#abbcf9",
                      "#819bf6",
                      "#5477ee",
                      "#3655c6",
                      "#243f9e",
                      "#008975",
                    ][i],
                  }}
                />
                <b>{g.out.length}</b>
                <span className={g.loss.length ? "loss" : ""}>
                  {g.loss.length
                    ? "−" + g.loss.length
                    : pending
                      ? pending + " open"
                      : g.entered.length
                        ? "100%"
                        : "—"}
                </span>
                <ChevronRight size={14} />
              </button>
            )
          })}
        </div>
        <aside key={selected.key + scope}>
          <header>
            <b>{selected.label}</b>
            <strong>
              {entered.length
                ? Math.round((100 * out.length) / entered.length) + "% through"
                : "No entries"}
            </strong>
          </header>
          <div className="flowStats">
            {[
              [entered.length, "Entered"],
              [out.length, "Advanced"],
              [loss.length, "Stopped"],
            ].map(([n, k]) => (
              <div key={k}>
                <strong>{n}</strong>
                {k}
              </div>
            ))}
          </div>
          {stages.length > 0 ? (
            <>
              <p>
                {checks.length} checks ·{" "}
                {checks.filter((s) => !done(s.status)).length} failed ·{" "}
                {stages.filter((s) => s.status === "reused").length} reused
              </p>
              <p>
                Median · Do {median("work")} · Verify {median("verify")}
              </p>
              <div className="evidence">
                {selected.key === "visual-review" && (
                  <Criteria agents={checks} />
                )}
                {[...stages]
                  .reverse()
                  .sort(
                    (a, b) => Number(done(a.status)) - Number(done(b.status)),
                  )
                  .map((s) => (
                    <details key={s.start}>
                      <summary>
                        #{s.n} · {s.check ? "V" + s.check : s.name} · {s.status}{" "}
                        · {fmt(total(s))}
                      </summary>
                      <Proof s={s} total={total} />
                    </details>
                  ))}
              </div>
            </>
          ) : (
            <div className="evidence">
              {entered.map((a) => (
                <section key={a.start}>
                  <b>
                    #{a.iteration} · {linked.get(a)?.action || "Pending"}
                  </b>
                  <p>{linked.get(a)?.note}</p>
                </section>
              ))}
            </div>
          )}
        </aside>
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
          Outside runner ·{" "}
          {clock(Object.values(sums).reduce((a, b) => a + b, 0))}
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
    s < 3600
      ? clock(s)
      : Math.floor(s / 3600) + ":" + clock(s % 3600).padStart(5, "0")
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
          [
            "Total elapsed",
            duration(
              task.elapsed +
                (["Approved", "Rejected"].includes(task.state)
                  ? 0
                  : wall - now),
            ),
          ],
        ].map(([name, value]) => (
          <div key={name}>
            <small>{name}</small>
            <strong>{value}</strong>
          </div>
        ))}
      </section>
      <TimeLedger
        attempts={attempts}
        revisions={revisions}
        decisions={decisions}
        now={wall}
        task={task}
        live={live}
        total={total}
      />
      <Funnel
        attempts={attempts}
        revisions={revisions}
        decisions={decisions}
        total={total}
      />
      <Audit
        attempts={attempts}
        total={total}
        revisions={revisions}
        decisions={decisions}
      />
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
                <b>
                  {stage}{" "}
                  {item?.status === "running" &&
                    clock(Math.max(0, wall - item.time))}
                </b>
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
                  {item?.status === "blocked"
                    ? "Waiting"
                    : item?.status || "queued"}
                </em>
                <p>
                  {stage === "Improve create-video" &&
                  item?.status === "blocked"
                    ? revision.brief?.criterion || item.detail
                    : item?.detail}
                </p>
              </div>
            )
          })}
          {revisions.map((r, i) => (
            <Comparison
              number={i + 1}
              key={r.review.time}
              record={r.comparison}
              decision={decisions.find(
                (d) => d.sha256 === r.comparison?.hashes[1],
              )}
            />
          ))}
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
                    ? (problem ? "Stopped at " : "Reworking ") +
                      (names[blocked.name] || blocked.name)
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
      <details className="history">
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
                <span>
                  {a.status} · {a.checks} checks
                </span>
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
                <code>{fmt(total(a))}</code>
              </summary>
              <small>
                Revision {a.revision} ·{" "}
                {a.stages.filter((s) => s.attempt > 1).length} retries ·{" "}
                {a.stages.filter((s) => s.reuse != null).length} reused ·{" "}
                {a.stages.filter((s) => s.check && !done(s.status)).length}{" "}
                failed checks
              </small>
              {a.end && (
                <small>
                  Until next run or decision ·{" "}
                  {fmt(
                    Math.max(
                      0,
                      Math.min(
                        attempts[a.iteration]?.start ?? wall,
                        decisions.find((d) => d.time >= a.end)?.time ?? wall,
                      ) - a.end,
                    ),
                  )}
                </small>
              )}
              {a.stages.map((s, j) => (
                <Proof key={j} s={s} total={total} />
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
