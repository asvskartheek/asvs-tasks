# Create a silent video

On a trusted copy of this package, use Python 3.10–3.13 with venv on macOS or Linux.
Review the scripts before running. They execute with your account permissions.
Run from the unpacked folder.

1. `sh task onboard` installs locked versions in .venv via pip and lists the input contract.
2. `sh task run example.json` creates a three-second silent motion study.
3. Read the JSON response. Deliver the film only on success. Repeat the command to resume.

For a different clip, supply a JSON file with integer seconds (1–8) and palette (lagoon or dusk).
No account, upload, speech, or publication. Only setup needs access to the package index.

Exit 0 means ready or passed. Exit 2 means invalid input or setup. Exit 3 means blocked.
Only deliver outputs listed by a passed invocation. Old files can remain after a failed recheck.
Each step has a deadline shared by its attempts and verification. The run budget excludes installation.
A verifier edit rechecks the cached file. A failed recheck blocks without automatically replacing the file.
