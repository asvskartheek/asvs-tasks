# asvs-tasks

Each top-level task directory contains a YAML contract, example request, Python workers and independent output checks. The shared [runtime](runtime/runtime.py) runs each step in a temporary directory, records verification evidence and resumes from verified files.

| Task | Input | Verified result |
| --- | --- | --- |
| [create-video](create-video/) | Seconds and palette | Silent 360×640 H.264 motion study |
| [summarize](summarize/) | Text | Word and line counts |

## Package a task

From the repository root on Linux or macOS with Python 3.10–3.13 and venv, run

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r summarize/requirements.txt
.venv/bin/python pack.py create-video
unzip create-video.zip -d dist/create-video
cd dist/create-video
sh task onboard
sh task run example.json
```

To share a task, send its ZIP and the SHA-256 printed by the packer. The recipient only needs the last two commands in the unpacked directory. Setup requires access to the Python package index. Review scripts before executing. Virtual environments isolate dependencies, and scripts still run with your account permissions.

## Run contract

Supply a JSON file matching the task's declared fields. A successful run returns a JSON object with status `passed`, output paths and step evidence. Deliver only those outputs. Each request gets a locked directory under `runs/` with state and an event log. A rejected invocation can leave older artifacts on disk.

Workers and checks share each step's time allowance across attempts. Changing only a verifier rechecks cached bytes. Damaged outputs are regenerated. Dependencies execute serially in declaration order. Budget timing excludes onboarding. The runtime supports trusted local Python programs on Unix. It has no publishing credentials, voice model or hosted service.

## Add a task

Copy the [summarize](summarize/) directory. Set its ID to the directory name and declare inputs, ordered steps, direct dependencies, unique output filenames, deadlines and attempts in task.yaml. Workers read input.json and copies of declared upstream files in the working directory. Write a nonempty file. A separate verifier reads the candidate and exits zero on success. The packer includes the declared scripts, manifest, dependencies, example, README and shared runner.

Run `.venv/bin/python tests/test_runner.py` from the repository root for the prototype's regression suite.
