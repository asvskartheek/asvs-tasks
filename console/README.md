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
Polling every second preserves playback and edits. Decision submission uses local HTTP.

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
iteration and includes editing and review waits through rejection or verified publication.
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
runner or revision server. With D1 configured, each stage checks its inputs
in code, runs a local batch, then requests agent review only on success.
Declared pronunciation records are checked before model calls. The independent
reviewer can discover additional names. Code applies the required visual
score floors after the reviewer supplies scores. Only verified cuts reach the
human checkpoint. A retry starts again with the cheap checks.

Eight base script questions share one prediction. Four opening-frame questions
share another prediction once the MP4 exists. Each batch records its own time,
CPU and memory alongside per-question probabilities. The two promotion
questions stop the stage at a provisional probability of 0.95 or higher.
Other questions are advisory by default. Preview a cutoff locally on a saved
answer without changing any decisions. Configure future runs with a JSON
object in ASVS_D1_THRESHOLDS, for example `{"subscribe":0.98,"focus":0.4}`.
Keys in MINIMUM in observations.py flag probabilities below the threshold.
Other keys flag probabilities at or above it. A null threshold is advisory.
Changes to these settings invalidate cached stage outputs.
Keep the check journal private because it includes excerpts from the script.

To measure a saved cut with the current profile and local model, run
`python3 console/probe.py <run-directory>` from the repository root.
This replaces local.json for that iteration after verifying the input hashes.
For D1 calibration on validated script and render inputs use
`create-video/.venv/bin/python console/probe.py <run-directory> --batch`.
It saves calibration.json separately. Neither command requests generation,
changes the approval journal or publishes.

Outside-runner time is partitioned using journal boundaries. Review wait starts
at verification for the original (an upper bound including package preparation)
or the recorded ready event for a revision. It ends at the decision. Dispatch
wait ends at the first worker event. A failed revision starts stopped wait.
Unclassified gaps might include manual editing. Active timers use the server
timestamp and a monotonic browser clock between polls.

## Feedback checks

Each revision inherits the private lessons.jsonl for that task. A revision request
records the cut digest and, for opening feedback, the normalized first line.
Music feedback adds a measured mix requirement. A failed story or visual
judgment records a rejected draft or frame fingerprint. These matches stop
the stage before any model call. A new candidate must pass code again.
The directed example also checks stone continuity and sale arithmetic, so
new drafts with the same contradictions fail even if their wording changes.

Feedback selects additional questions for the same D1 batch. The editing
supervisor may also propose bounded, advisory yes/no questions about the
spoken opening or ending. Feedback never executes code or sets thresholds.
The Feedback checks view compares probabilities for matching questions
and models against a separate baseline from the previous reviewed script.
A single pair cannot establish accuracy or retention. Timings describe actual
checks and exclude hypothetical savings. Historical runs keep their results.

## Delivery after approval

The lifecycle shows creation, verification, owner review, publishing and link
verification. Approval alone does not upload anything. After an explicit owner
approval, use the current Run folder and the version returned by the Review
surface. Confirm the selected account and copy against the actual platform.
Record `python3 console/delivery.py ROOT PLATFORM sharing VERSION` once immediately
before sharing. For Instagram also follow post-instagram's receipt procedure.
An existing sharing record signals a possible external side effect. Reconcile
it on the platform before doing anything else.

After locating the matching post, record the observed canonical link with
`python3 console/delivery.py ROOT PLATFORM published VERSION URL`. Check the live
link, account, visibility, video, caption and any approved comment. Record
`verified` with the same URL only after those checks pass. These commands record
local observations. They cannot independently authenticate a remote post.
The task ends when all approved destinations have verified links or the owner
rejects the cut.

## Ten-iteration review

Iteration reviews group complete runner attempts across all owner revisions.
A failed step retry belongs to its parent iteration. A single iteration can
miss several criteria. Each count records a criterion once per iteration.
Timing covers runner work only. The cost subtotal includes only instrumented
agent checks inside that window. Missing provider data stays unknown.

Before the console dispatches or executes another revision, every complete
group of ten needs a diagnosis, a proposed change and a test. The operator
records this against the original run folder using
`python3 console/cycles.py ROOT END_ITERATION DIAGNOSIS CHANGE TEST`.
The journal binds the analysis to that window's timing, artifact hashes and
failure reasons. Editing the underlying evidence makes that entry stale.
The watcher picks up queued revision requests after analysis. The review
does not authorize publication. The standalone create-video CLI applies the same analysis windows outside
the revision scheduler. See create-video/README.md.

The directed example checks the timing of the wide balance view against a
provisional 40% limit. It uses recorded speech lengths, the renderer's gap
allocation and planned shot transitions. This is a composition constraint
for this particular film. It has no audience-retention interpretation.
The visual reviewer still judges independent decoded frames. A failed hook
or composition stores a fingerprint at the cited time for future attempts.

An operator can include storyboard studies in a revision's previews.jsonl.
Each row contains start, ready, evidence and checks from a separate preview
journal. Preview time and results stay out of runner iteration counts.

A repeated visual miss also pauses console retries early. Three consecutive
completed attempts in the current window with the same failed criterion,
score and minimum require analysis. This provisional threshold does not
relax the visual rubric. A strategy change can be recorded with the same
command using the last iteration of the early stop.

For a cheaper check of a changed renderer, use the configured local D1 and
private video profile with
`create-video/.venv/bin/python console/study.py REVISION_RUN`. This costs
Modal compute and one agent call if local checks succeed. It validates
the existing script and speech digests and renders only selected frames.
The preview journal is separate from the verification and decision journals.
A successful study still requires a full encode and independent MP4 review.

The error analysis panel counts distinct script, speech and render hashes
and compares the recorded criterion scores. The timestamp list preserves the
reviewer's claims for inspection. The operator may store independently checked
findings in the original run's private diagnoses.jsonl, one object per line
with the window id, findings (title and detail) and test. Recording findings
does not release retries or grant any publication permission.

## Subtasks

The latest iteration exposes a nested dependency graph. Select a task to inspect its
children, their prerequisites, check timings and evidence. A join waits for every
prerequisite. Reused files point to the iteration that checked them. Earlier runs
remain accessible through the duration chart. Improve groups error analyses,
preview experiments and revision events. A recorded event alone grants no approval.

The graph projects runtime evidence. The runner enforces dependencies, and
the publishing path separately verifies the signed decision against the current cut.

## Monitor several sessions

Start the monitor with `python3 server.py ../runs/primary --monitor ../runs/sessions.json`.
The registry is a local allowlist. The first entry opens by default. A link such as
`http://127.0.0.1:4817/#task=design` selects a task. The server reads the registry
on every scan. It does not accept publication decisions or run revision workers. Optional feedback routing and local previews are scoped to individual tasks.

```json
{
  "design": {"label":"Design","path":"/absolute/path/to/a/run"},
  "build": {"label":"Build","path":"/absolute/path/to/another/run","sequential":true}
}
```

Use sequential only for a known serial producer whose forecast omits dependencies.
Each root has its own live.jsonl, checks.jsonl and revision history. A missing feed
leaves the others available. No recorded checks means no verification count.

## Emit events from another agent session

Use a separate directory for each task and reuse it for its iterations. From the console directory,
create a plan in an ignored runs directory.

```json
{"task":"Collect and inspect","title":"Example task","steps":[
  {"step":"Collect","needs":[],"seconds":30},
  {"step":"Inspect","needs":["Collect"],"seconds":20}
],"checks":[
  {"step":"Collect","id":"files","question":"Are inputs present?","metric":"Files received","op":"min","value":1},
  {"step":"Inspect","id":"errors","question":"Did validation pass?","metric":"Validation errors","op":"max","value":0}
]}
```

```sh
python3 track.py ../runs/example start --plan ../runs/plan.json
python3 track.py ../runs/example running Collect
python3 track.py ../runs/example verifying Collect
python3 track.py ../runs/example passed Collect "Replace with actual verification evidence" --measurements '{"files":1}'
```

Record events at work boundaries. Each pass requires a verification phase and evidence.
Use failed with a reason to close a failed iteration. A join requires all prerequisites.
The adapter records events only. Its parallel ETA uses the longest remaining dependency
path. The stacked chart counts overlapping stage time once. Test a live monitor with
`node monitor-smoke.mjs` on port 4817.


### Task and instance

Reuse the same plan in different run directories to create separate instances.
The version hashes the task name, step dependencies and shared checks. The title,
estimates, instance ID and optional local checks are outside that hash.
Each iteration saves its own snapshot. Use the optional `local` array for instance
checks with the same schema as `checks`. Change the reusable plan deliberately to
promote a check. Existing instances retain their snapshots.

After a failure, supply a `reason`, preserve the earlier checks and add a check for
the failed step before starting again. The adapter validates producer-reported
measurements against limits. It cannot independently verify their provenance.
Older direct journal writers remain observable without enforcement.

### Optional owner feedback

Keep the registry in an ignored, private directory. A task can specify a local
Codex thread UUID in `thread`, its matching local transcript path in `chat` and
an epoch timestamp in `since`. Only link a dedicated task session. Its owner
messages and visible assistant updates after that point are displayed on localhost.
Never include the registry or journals in a shared commit. The active turn can
supersede an older run. Its updates and timer appear above collapsed run history.
A completed turn alone does not imply delivery or approval.

Set `outputs` to a dedicated local export directory or `media` to one MP4.
The monitor selects the newest MP4 older than three seconds and binds notes
to its digest. Playback does not indicate approval. The feedback form submits
only on an explicit click. It calls `codex queue --thread … --message … --resume`
for the registered task. Queued means CLI acceptance only. A saved note with
a failed or uncertain queue status may need reconciliation before resending.

Each nonempty feedback line creates a finding in the per-thread feedback journal
next to the registry. A linked chat message can be split into findings using
the message ID as `note`. Journal records are one JSON object per line.

- Finding fields are `type=finding`, `id`, `note`, `time` and `text`.
- Verification fields are `type=verification`, matching finding `id`, `iterationStart`,
  `hash`, `time`, `method`, boolean `passed` and nonempty `evidence`.
- The owning session records verification. Check time must follow the finding
  and iteration start. Previous checks do not transfer to a new cut.

An open finding overrides Verified in the monitor. This is a display and evidence
gate. It cannot prevent a separate producer from writing its own completion event.

### Review widgets

Open `/review#task=<registry-key>`. For video, use the scrubber or one-second
controls, then Comment at the desired second. Add comment stages a note
locally so the owner can continue watching. Send delivers the notes as one
message to the selected task. Each timestamp becomes its own finding. ffprobe
must be on the server's PATH. The preview filename can differ from an in-progress
iteration. Drafts remain in local browser storage until cleared or sent.
Queued means the CLI accepted a message. Received means the matching ID was
observed in the linked transcript. Neither verifies a fix or grants approval.

For source review, set `sources` in the private registry to a mapping from display
filename to absolute path. Choose up to four non-sensitive UTF-8 source files
available for local review. Click a line, then Shift-click a second line to
select a range. The server checks the source hash before accepting feedback.
To annotate this console, enable `ui` on its own task. Pin on page captures
an element reference, viewport and relative coordinates. Escape cancels.

For the local three-feed setup, run `node review-smoke.mjs` from console with
both media and console widgets configured. The browser intercepts feedback
requests. Run `python3 stress.py --clients 12 --requests 48` to verify concurrent
task selection and measure response times. Dashboard polls share one snapshot per task per scan. Submission checks and video reads use live data.

### Continuous tracking

In monitor mode the server scans every registered task once per second on
a monotonic clock, even with no browser attached. Open the live indicator
for scan counts, missed intervals and errors. GET /pulse returns the latest
health snapshot and up to 60 measured intervals in milliseconds. A delayed
or failed scan keeps the last snapshot and flags it as stale. The monitor
records status changes beside the registry in a rotating .events.jsonl file.
It does not schedule model calls, trigger generation or change a task.
Tracking requires the computer to be awake and the server running.
