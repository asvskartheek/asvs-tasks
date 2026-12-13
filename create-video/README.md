# Create a narrated explainer

Give the agent three fields in YAML or JSON.

```yaml
topic: Why moving a flashlight closer makes a shadow bigger
length: 18s
format: reel
```

Use `reel` for 720×1280 (9:16) or `youtube` for 1280×720 (16:9).
Both accept 10–180 whole seconds, including `90`, `90s`, `1m30s`, `"1:30"` and `2min`.
The result is an English MP4 with animated illustrations, narration and timed caption groups.
Publication is a separate human decision.

## Run from the repository

```sh
cd create-video
sh task onboard
sh task estimate request.yaml
sh task run request.yaml
```

Save the three fields in request.yaml or use the bundled example.json.
Report the estimated finish and deadline before starting. The first forecast uses author estimates.
The run can incur agent and Modal charges. Allow 30 minutes after onboarding.
Read stdout as JSON. Only deliver `outputs.render` when `status` is `passed`.
Listen to the final audio and inspect the frames before handing it over.
If a name sounds wrong, correct the private pronunciation record and run again.
Never substitute another voice or post a video automatically.

## One-time private setup

Use a trusted host with Python 3.10–3.13, venv, a signed-in JSON agent and a Modal account
configured in ~/.modal.toml. Put an authorized audio reference in a private Modal volume.
Create ~/.config/asvs-tasks/create-video.json with mode 600, or set ASVS_VIDEO_PROFILE to
its absolute path. Replace the placeholders and use your own authorized reference.

```json
{
  "home": "/home/example",
  "agent": ["/usr/local/bin/claude", "-p", "--no-session-persistence", "--tools", "", "--strict-mcp-config", "--output-format", "json"],
  "volume": "private-voices",
  "voice_path": "reference.wav",
  "voice_sha256": "<64 lowercase hex digits of the reference file>",
  "instructions": "<full private Pocket TTS policy including https:// reference and pronunciation instructions>",
  "pronunciations": {}
}
```

The writer reads a prompt on stdin and returns one JSON object on stdout, directly or as a JSON string in `result`.
The visual reviewer uses the same executable with Claude-compatible stream-json input and output.
For a different writing backend, set `vision_agent` to a separate signed-in vision command array.
It must accept inline JPEG images and return a result event with JSON text. Use a fresh session
with tools disabled. A missing or failed reviewer blocks handoff. Only use trusted providers. The writing and review agent and the Modal jobs receive the private instructions. The vision agent also receives sampled frames.
Keep profiles, voice files and run directories out of shared packages. Onboarding probes local setup.
Remote login, model access and reference bytes are verified during use.

Require native pronunciation for names and places. Verify unfamiliar names with native-speaker
audio or authoritative guidance before approving a record. Ask the owner if uncertain.
For each verified term add an entry keyed by its exact spelling with `say` (plain-letter respelling),
`source` (HTTPS evidence URL) and `approved` (true). Only speech receives respellings.
The checker requires records for flagged names. It cannot authenticate a source or hear the result.

## What blocks delivery

1. The runner validates all three fields before generation.
2. Code checks scene count, pacing and drawing bounds. A fresh agent call reviews topic fit,
   claims, story and illustrations. A rejected draft gets one retry with the previous draft and check feedback.
   The review is a judgment. Verify factual sources separately.
3. Modal checks the pinned reference before Pocket TTS runs. The verifier checks script identity,
   speech text, scene coverage, levels and timing before rendering.
4. Modal renders and mixes the MP4. A single-threaded local decode checks stream formats,
   dimensions, 24 fps, frame count, diagram motion, audio duration, loudness and upstream hashes.

5. A fresh vision agent reviews at least 13 decoded frames including the opening, intermediate shots and payoff.
   For videos over a minute, the reviewer also sees intermediate samples every four seconds.
   Each of the opening hook, topic specificity, composition and visual progression must score at least
   3/4. A generic but competent execution scores 2. Each rating needs timestamped evidence.
   The verifier binds the report to the exact video digest. A passing run includes `outputs.visual-review`.
   Sampling can miss brief defects. The person reviewing the film still makes the publication decision.

A blocked result names the failing step. Inspect its events, correct the cause and rerun.
Verified intermediate files can be reused. A changed verifier rechecks its cached file.

## Directed reel example

The weights.json example uses a fixed storyboard in weights.py and a procedural
balance renderer. It still requires the independent story, audio, video and visual
checks. The spoken name Indus needs an approved entry in the private profile.
Check [Cambridge pronunciation](https://dictionary.cambridge.org/pronunciation/english/indus)
and listen to the actual output. The local revision worker can provision this
entry in a temporary copy without changing the original profile.

## Analyze retries

The CLI pauses before a new run after ten completed iterations or three
consecutive matching failed visual scores within a window. Use the same
request and run directory to inspect evidence without starting any workers.

```sh
sh task analysis request.yaml
sh task analysis request.yaml --record WINDOW_ID "observed cause" "specific change" "verification plan"
```

Use the pending window ID from the first command. Recording a diagnosis
alone cannot publish or override a failed check.

### Scope of checks

The shared pipeline checks the script, pronunciation records, audio, encoded media
and visual quality. Feedback and rejected artifacts stay in the run's journal.
A D1 observation without a threshold is a measurement only.

The bundled weights example has its own artwork and checks. The trusted selector
in contracts.py matches the topic, format, length and authored shot sequence.
Only that example uses weights_checks.py for continuity, puzzle timing, layout,
shot coverage and its extra review brief. The same independent visual minimums
apply to every film. The automatic revision editor currently supports this example.
