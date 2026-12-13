# Task Console

Use Python 3.11+, Node 22+ and a trusted local run. From this directory run
`npm ci && npm run build`, then `python3 server.py ../create-video/runs/<run-id>`.
Open http://127.0.0.1:4817/ and run `npm test` with Chrome installed.
Start the task first so the run folder exists. The authored example uses
`sh task run weights.json` inside create-video after private onboarding. This incurs provider costs.

The server reads live.jsonl as the runner writes it. Each attempt includes the worker and verifier.
Select an iteration bar for step durations and failures. Select a check to see its evidence.
CPU is measured on the host. The remaining time sums outstanding estimates less elapsed work,
with zero remaining for an overdue step. After two successful generations for the same request
and step, the console uses the median of up to five recent durations, including earlier code
revisions. The original runner forecast stays in live.jsonl. The running bar measures time
against that estimate. Only a verified result can reach 100 percent. Reused evidence comes from state.json.
The server emits two A2UI 1.0 surfaces. Run and Review use a local React catalog with dynamic
JSON string bindings. The browser applies only updateDataModel after initial mount.
Polling every two seconds preserves playback and edits. Decision submission uses local HTTP.

## Review

After create-video and post-instagram pass, place a JSON file in an ignored runs folder.
Use the signed-in accounts and the exact proposed visibility and copy.

```json
{
  "YouTube Shorts": {"account":"Example","channel":"channel-id","visibility":"Public","title":"Title","caption":"Description"},
  "Instagram Reels": {"account":"@example","visibility":"Public"}
}
```

Run `python3 prepare.py <video-run-dir> <instagram-run-dir>/reel.zip <copy.json>`.
The kit supplies the cover, Instagram caption and first comment. Only a verified video run
can expose media. Mark a time before requesting changes. An approval covers the selected
destinations only. Decisions append to decisions.jsonl. The latest entry must match the
current run, visual report, video, cover and complete manifest. A new run invalidates prior decisions.

For chat fallback, show the same cut, copy, account and visibility, obtain an explicit decision,
then use `python3 server.py <run-dir> --decision '<json>'`. Include version and revision from
the reviewed Review payload, action (approve, reject or revise), targets (exact platform
keys), at (seconds) and note. Never transplant a decision to an updated version.
Before any manual handoff re-read the current Review payload and match the decision to
the exact outgoing bytes and fields. A journal entry alone cannot authorize publication.

No publisher, upload route or credentials are included. This is a single-owner loopback
prototype. Other processes running as that user are trusted. Keep logs private and avoid
port forwarding. Local checks cannot authenticate the reviewer or platform. Use the
platform task's receipt and duplicate checks separately.

## Run revisions locally

With create-video and post-instagram environments installed, start
`python3 server.py <original-run> --revisions`. This opt-in mode can spend agent and
Modal credits. Keep the server running. It checks the journal every second and processes
the latest matching revision request even after a restart. Without this flag decisions
are journaled only. Each request claims one private folder under revisions. A stale
decision, approval or rejection cannot trigger work.

The worker specializes in the directed Indus example. It reads the prior review,
proposes a criterion, rewrites narration and adjusts lighting and beam motion. Unsupported
changes stop for editing. An isolated task copy runs the unchanged verification chain.
The additional opening comparison uses matching frame times and the first line of each
cut. It cannot measure audience retention. A criterion that distinguishes the two
cuts informs the next edit in this lineage. It never changes shared code or relaxes
verification. Review history and worker errors stay with the run.

A blocked or interrupted job keeps its claim to prevent repeated charges. Inspect
work.jsonl and worker.log before manual recovery. The new cut needs its own decision.
Finish audio and pronunciation review manually before accepting any platform handoff.

## Task metrics

The original run folder is the task identity. The console folds its events and
all claimed revisions into one history. An iteration starts each time the runner
starts, including a retry that reuses prior outputs. Step retries count additional
attempts within one iteration. Owner revisions count distinct accepted change
requests. Renders count newly generated MP4s that passed technical verification,
including those subsequently returned by the visual reviewer.

Runner time sums pipeline execution intervals. Total elapsed starts at the first
iteration and includes editing and review waits until approval or rejection.
The time bar estimates the current iteration only. An unsuccessful iteration is
retained in history while work continues under the same task.

The A2UI Run renderer uses a shadcn/ui Toggle Group. Each bar represents one
iteration and its height reflects wall time. Step retries stay in the same
iteration. The method filters select individual measurements from checks.jsonl.
Older histories have one verifier interval per step. Some intervals include
nested agent calls, so adding durations across methods would double-count time.
Cache hits do not produce check events. Historical missing measurements are
shown as dashes. Human decisions are linked by render hash and decision time.

Code and D1 report wall time, process CPU seconds including completed children,
and the measuring process's peak resident memory so far. This excludes child
memory and GPU allocations. Agent usage and estimated USD cost come directly
from provider responses when available. Model startup is separate from D1
question counts. Local rechecks are marked and do not change approval or gate
outcomes. Performance percentiles use linear interpolation on fresh attempts.

## Local screening

Set ASVS_D1_PYTHON to an absolute Python executable with mlx_vlm.decision and
ASVS_D1_MODEL to a local D1 Omni MLX model directory before starting the
runner or revision server. Five advisory text questions run offline during
fresh story verification. The independent story and visual gates still run.
Keep the check journal private because it includes excerpts from the script.

To measure a saved cut with the current profile and local model, run
`python3 console/probe.py <run-directory>` from the repository root.
This replaces local.json for that iteration after verifying the input hashes.
It never requests generation, changes the approval journal or publishes.

Outside-runner time is partitioned using journal boundaries. Review wait starts
at verification for the original (an upper bound including package preparation)
or the recorded ready event for a revision. It ends at the decision. Dispatch
wait ends at the first worker event. A failed revision starts stopped wait.
Unclassified gaps might include manual editing. Active timers use the server
timestamp and a monotonic browser clock between polls.
