import array
import io
import json
import math
import re
from pathlib import Path
import sys
import wave
import zipfile
sys.path.insert(0, str(Path(__file__).resolve().parent))
from observations import observe
from provider import fingerprint, profile, stop

cfg = profile()
story = json.loads(Path("story.json").read_text())
count = len(story["scenes"])
with zipfile.ZipFile("speech.zip") as z:
    with observe("Voice and scene binding") as observation:
        info = json.loads(z.read("voice.json"))
        if (info["engine"], info["route"], info["voice_sha256"], info["story_sha256"]) != (
            "pocket-tts","modal",cfg["voice_sha256"],fingerprint("story.json")):
            stop("Wrong voice, compute route or script")
        if len(z.namelist()) != count+1 or len(info["lines"]) != count:
            stop("Incomplete narration")
        observation.update(scenes=count)
    with observe("Pronunciation and spoken text") as observation:
        expected = [scene["line"] for scene in story["scenes"]]
        for name in sorted(story["names"], key=len, reverse=True):
            entry = cfg.get("pronunciations", {}).get(name, {})
            if entry.get("approved") is not True or not entry.get("say"):
                stop("Unapproved pronunciation")
            pattern = r"(?<!\w)" + re.escape(name) + r"(?!\w)"
            expected = [re.sub(pattern, lambda _: entry["say"], line) for line in expected]
        if expected != info["lines"]:
            stop("Speech text differs from approved script")
    with observe("PCM, clipping and silence") as observation:
        durations = []
        for i in range(count):
            with wave.open(io.BytesIO(z.read(f"{i:03d}.wav"))) as w:
                if w.getparams()[:3] != (1,2,24000):
                    stop("Expected mono PCM16 at 24 kHz")
                a = array.array('h', w.readframes(w.getnframes()))
                if len(a)<12000 or len(a)!=w.getnframes() or max(map(abs,a))>=32766:
                    stop(f"Truncated or clipped voice at scene {i+1}")
                rms = math.sqrt(sum(v*v for v in a)/len(a))
                if rms < 200:
                    stop(f"Silent scene {i+1}")
                durations.append(round(len(a)/24000,4))
        observation.update(clips=len(durations))
with observe("Narration pacing") as observation:
    ratio = sum(durations)/story["length"]
    if not .55 <= ratio <= 1.15:
        stop(f"Narration {sum(durations):.1f}s cannot fit {story['length']}s naturally. Revise the script before render.")
    observation.update(ratio=ratio)
print(json.dumps(dict(voice='verified Pocket TTS',route='modal',seconds=durations,ratio=ratio)))
