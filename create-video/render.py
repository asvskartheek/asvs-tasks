import json
import math
import subprocess
from pathlib import Path
from imageio_ffmpeg import get_ffmpeg_exe

scene = json.loads(Path("scene.json").read_text())
bg, wave, sun = [bytes.fromhex(c) for c in scene["colors"]]
w, h = 360, 640
cmd = [get_ffmpeg_exe(), "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
       "-s", f"{w}x{h}", "-r", "24", "-i", "-", "-an", "-threads", "1",
       "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast",
       "-movflags", "+faststart", "film.mp4"]
with subprocess.Popen(cmd, stdin=subprocess.PIPE) as encoder:
    for i in range(scene["frames"]):
        phase = math.tau * i / scene["frames"]
        cy = 290 + 82 * math.cos(phase)
        frame = bytearray(bg * (w*h))
        for y in range(int(cy)-81, int(cy)+82):
            r = int(math.sqrt(max(0, 80**2-(y-cy)**2)))
            start = (w*y + w//2 - r)*3
            frame[start:start+6*r] = sun * (2*r)
        for y in range(340, h, 8):
            center = int(w/2 + 16*math.sin(phase + y/14))
            r = int(50 + 32*math.cos(phase*2 + y/10) + (y-340)/5)
            start = (w*y + center-r)*3
            for j in range(3):
                frame[start:start+6*r] = wave * (2*r)
                start += w*3
        encoder.stdin.write(frame)
    encoder.stdin.close()
    if encoder.wait():
        raise SystemExit("Encoder failed")
