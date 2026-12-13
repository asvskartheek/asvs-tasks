# Post an Instagram Reel

Give the agent one finished 9:16 H.264 MP4 and a request to post it on Instagram. The agent writes the copy, chooses the cover and operates signed-in Chrome. The runner prepares files offline. Its passed status only verifies the kit.

## Agent workflow

Target under five minutes from receiving the video to verifying the live comment. Budget 60 seconds for inspection and writing, 45 for packaging, 135 for upload and processing and 45 for verification. Report elapsed time and any overrun. Network speed, login and platform processing can extend this window.

Use Python 3.11–3.13, FFmpeg and ffprobe on PATH (Homebrew, /usr/local/bin or /usr/bin for workers). Unzip the task into a persistent private folder. Run these commands there, keeping request files and review images in a fresh private working directory per video.

    sh task onboard
    mkdir -p runs
    job=$(mktemp -d "$PWD/runs/job.XXXXXX")
    (cd "$job" && python3 ../../inspect_video.py /absolute/path/to/video.mp4 > request.json)

1. Inspect review.jpg and play unclear sections including audio. Check embedded subtitles, duration and any credits. Write caption and comment in request.json yourself. Open with a concrete detail, explain one takeaway, preserve qualifications and add relevant tags. Ask a new question tied to the ending in the first comment. Match the language of the video. Choose cover_ms at a sharp frame with a legible title and centered subject. Keep the original audio and video unchanged.
2. Run `sh task run "$job/request.json"`. Extract the returned reel.zip into the job directory. Check cover.jpg visually at grid size. Adjust cover_ms and rerun if necessary.
3. Publish only when requested. In Chrome verify the signed-in handle and check recent Reels for duplicates. Resolve ambiguous accounts before upload. Create → Post → video.mp4 → 9:16 → Next → Cover photo → Select from computer → cover.jpg. Verify the full trim range, audio and cover. Next → paste caption.txt. Check disclosure settings for synthetic media and leave other destinations off.
4. Immediately before Share, run the first receipt command below. Stop on failure. Click Share once. Wait for confirmation, open the new profile entry and match author, caption and video. Copy the observed canonical permalink into url. Record published. Check existing comments, record commenting, then post comment.txt once. Reload and verify the author and comment before recording verified. Return the permalink and elapsed time.

    python3 receipt.py "$job/request.json" "$handle" sharing
    python3 receipt.py "$job/request.json" "$handle" published "$url"
    python3 receipt.py "$job/request.json" "$handle" commenting "$url"
    python3 receipt.py "$job/request.json" "$handle" verified "$url"

Set handle to the observed username. The local ledger lives under runs/handle/video-digest. Reuse the same task installation. On interruption inspect the ledger and profile before resuming. A sharing or commenting marker indicates an uncertain external effect. Never automatically repeat it. If the post exists, resume from its permalink. Report unresolved states instead of claiming success. Receipts record agent observations and cannot independently authenticate Instagram.
