# Introducing Task

**Task is a proposed primitive for handing work to an agent.** A skill can teach an agent how to do the work. A Task packages the outcome, the limits on execution, and the checks that decide whether an agent can deliver it.

Give a fresh agent one ZIP and a request like this.

> Make an 18-second reel explaining why a shadow grows when a flashlight moves closer. Tell me when you expect to finish. Deliver the verified video and tell me which steps you could reuse.

The receiving agent can set up the tools, estimate a finish time and run the job without the original conversation. A second invocation can reuse verified results in the same workspace. If the check changes, the runner tests the existing output again. If the output is damaged, it repairs the affected step.

[Read the launch post and watch the explainer](https://asvskartheek.github.io/blog/introducing-task/)

## Try a Task

Each top-level task directory contains a YAML contract, example request, Python workers and independent output checks. The shared [runtime](runtime/runtime.py) runs each step in a temporary directory, records verification evidence and resumes from verified files.

| Task | Input | Verified result |
| --- | --- | --- |
| [create-video](create-video/) | Topic, length and format | Narrated MP4, 9:16 reel or 16:9 YouTube |
| [motion-study](motion-study/) | Seconds and palette | Silent 360×640 H.264 motion study |
| [summarize](summarize/) | Text | Word and line counts |

## Package a task

Set up the [private voice and agent profile](create-video/#one-time-private-setup) on the receiving host for create-video. For an offline generation example, substitute motion-study throughout.

From the repository root on Linux or macOS with Python 3.10–3.13 and venv, run

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r summarize/requirements.txt
.venv/bin/python pack.py create-video
unzip create-video.zip -d dist/create-video
cd dist/create-video
sh task onboard
sh task estimate example.json
sh task run example.json
```

To share a task, send its ZIP and the SHA-256 printed by the packer. The recipient runs the last three commands after host setup in the unpacked directory. Setup requires access to the Python package index. Review scripts before executing. Virtual environments isolate dependencies, and scripts still run with your account permissions.

## Finish time

`sh task estimate request.json` predicts a finish timestamp with the host's UTC offset, lists the cost in seconds of each step, and flags forecasts that exceed the deadline. The estimate is read-only. Each run also prints a forecast to stderr before work and refreshes it after each step. Stdout remains one JSON result with finish time and signed forecast error in seconds. Positive error means late.

Initial values are author estimates (`estimate_s`, falling back to the step timeout, 10 ms for reuse). After successful steps the runner uses the median of up to 25 local samples for the same version, runtime, requirements, worker, verifier, step, mode and requested seconds. See `samples` and `basis` in the forecast. Different input complexity or retries can change the result. Time history stays in `.timings/` and `runs/<request>/timing.jsonl`, outside the shareable ZIP. The forecast covers execution after setup.

## Run contract

Supply a YAML or JSON file matching the task's declared fields. A successful run returns a JSON object with status `passed`, output paths and step evidence. Deliver only those outputs. Each request gets a locked directory under `runs/` with state and an event log. A rejected invocation can leave older artifacts on disk.

Workers and checks share each step's time allowance across attempts. Changing only a verifier rechecks cached bytes. Damaged outputs are regenerated. Dependencies execute serially in declaration order. Budget timing excludes onboarding. The runtime supports trusted local Python programs on Unix. It has no publishing credentials, voice model or hosted service.

## Add a task

Copy the [summarize](summarize/) directory. Set its ID to the directory name and declare inputs, ordered steps, direct dependencies, unique output filenames, deadlines and attempts in task.yaml. Workers read input.json and copies of declared upstream files in the working directory. Write a nonempty file. A separate verifier reads the candidate and exits zero on success. The packer includes the declared scripts, manifest, dependencies, example, README and shared runner.

Run `.venv/bin/python -m unittest discover -s tests` from the repository root for the prototype's regression suite.
