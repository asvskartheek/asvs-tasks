"""Decode both streams. Reject a different story, wrong layout, truncated or static output."""
import json
from pathlib import Path
import re
import subprocess
import sys
from imageio_ffmpeg import get_ffmpeg_exe
sys.path.insert(0, str(Path(__file__).resolve().parent))
from provider import fingerprint, stop

request=json.loads(Path("input.json").read_text())
w,h=(720,1280) if request["format"]=="reel" else (1280,720)
duration=request["length"]
# Restrict motion evidence to the artwork. The progress bar alone always moves.
crop="600:500:60:340" if w==720 else "600:500:618:105"
p=subprocess.run([get_ffmpeg_exe(),"-nostdin","-hide_banner","-nostats","-xerror","-threads","1",
                  "-i","final.mp4","-filter_threads","1","-map","0:v:0","-vf",f"crop={crop},scale=128:128",
                  "-threads","1","-f","framemd5","-","-map","0:a:0","-af","aformat=channel_layouts=mono,volumedetect","-f","null","-"],
                  text=True,capture_output=True)
if p.returncode:
    stop("Both audio and video must decode completely")
metadata=p.stderr.split("Stream mapping:")[0]
if fingerprint("story.json")+"-"+fingerprint("speech.zip") not in metadata:
    stop("MP4 belongs to another story or narration")
if not re.search(rf"Video: h264.*\b{w}x{h}\b.*\b24 fps",metadata) or not re.search(r"Audio: aac.*48000 Hz",metadata):
    stop("Wrong codec, dimensions, frame rate or soundtrack")
frames=[line.rsplit(",",1)[-1] for line in p.stdout.splitlines() if not line.startswith("#")]
if len(frames)!=duration*24 or len(set(frames)) < duration*4:
    stop("Duration or frame diversity failed")
samples=re.findall(r"n_samples: (\d+)",p.stderr)
if not samples or abs(max(map(int,samples))-duration*48000)>1024:
    stop("Audio duration does not match requested length")
rms=re.search(r"mean_volume: (-?[\d.]+) dB",p.stderr)
if not rms or not -36 < float(rms[1]) < -6:
    stop("Missing, quiet or overloaded soundtrack")
print(json.dumps(dict(seconds=duration,frames=len(frames),width=w,height=h,mean_db=float(rms[1]))))
