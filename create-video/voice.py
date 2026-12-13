"""Create only approved Pocket TTS speech on a remote CPU."""
from pathlib import Path
import json
import re
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from provider import fingerprint, setup_remote, stop


def synthesize(lines, filename, expected):
    from pathlib import Path
    import hashlib
    import io
    import numpy as np
    from scipy.io.wavfile import write
    import torch
    from pocket_tts import TTSModel
    path = Path("/voices") / filename
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError("The approved voice checksum does not match")
    torch.set_num_threads(2)
    torch.manual_seed(52)
    model = TTSModel.load_model(temp=0.62)
    state = model.get_state_for_audio_prompt(str(path))
    results = []
    for line in lines:
        a = model.generate_audio(state, line).numpy().astype(np.float32).reshape(-1)
        peaks = np.flatnonzero(np.abs(a) > 0.015)
        if not len(peaks):
            raise ValueError("No speech detected")
        a = a[max(0,peaks[0]-1800):peaks[-1]+3300]
        a *= min(3, 0.11 / (np.mean(a*a) ** .5), .91/np.max(np.abs(a)))
        buf = io.BytesIO()
        write(buf, 24000, (a*32767).astype(np.int16))
        results.append(buf.getvalue())
    return results


def main():
    cfg = setup_remote()
    import modal
    story = json.loads(Path("story.json").read_text())
    lines = [s["line"] for s in story["scenes"]]
    for name in sorted(story["names"], key=len, reverse=True):
        record = cfg.get("pronunciations",{}).get(name,{})
        if not record.get("approved"):
            stop("Unapproved pronunciation")
        lines = [re.sub(r"(?<!\w)"+re.escape(name)+r"(?!\w)", lambda _:record["say"], line) for line in lines]
    app = modal.App("asvs-create-video-voice")
    image = (modal.Image.debian_slim(python_version="3.12").apt_install("ffmpeg")
        .pip_install("pocket-tts","scipy","numpy","librosa","faster-whisper==1.1.1","torch"))
    volume = modal.Volume.from_name(cfg["volume"])
    worker = app.function(image=image, volumes={"/voices":volume}, serialized=True,
        env={"AGENT_INSTRUCTIONS":cfg["instructions"]}, cpu=3, memory=4096,
        timeout=550, retries=0, max_containers=2, scaledown_window=5)(synthesize)
    with app.run():
        batches = [lines[i::2] for i in range(2)]
        chunks = list(worker.map(batches, kwargs={"filename":cfg["voice_path"],"expected":cfg["voice_sha256"]}))
    with zipfile.ZipFile("speech.zip","w") as z:
        z.writestr("voice.json", json.dumps({"engine":"pocket-tts","route":"modal",
                    "voice_sha256":cfg["voice_sha256"],"story_sha256":fingerprint("story.json"),
                    "lines":lines}))
        for i in range(len(lines)):
            z.writestr(f"{i:03d}.wav", chunks[i%2][i//2])


if __name__ == "__main__":
    main()
