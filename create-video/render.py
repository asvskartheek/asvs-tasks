"""Render only the approved story and owner speech. All encoding runs remotely."""
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from provider import fingerprint, setup_remote


def encode(story, speech, stamp):
    import io
    import json
    import math
    from pathlib import Path
    import subprocess
    import wave
    import zipfile
    from PIL import Image, ImageDraw, ImageFont
    portrait = story["format"] == "reel"
    w,h = (720,1280) if portrait else (1280,720)
    length = story["length"]
    rate = 24
    scenes = story["scenes"]
    pieces = []
    with zipfile.ZipFile(io.BytesIO(speech)) as archive:
        for i in range(len(scenes)):
            with wave.open(io.BytesIO(archive.read(f"{i:03d}.wav"))) as wf:
                pieces.append(wf.readframes(wf.getnframes()))
    raw_total = sum(map(len,pieces))/48000
    tempo = max(1.0,raw_total/(length-.075*len(pieces)))
    if tempo > 1.18:
        raise RuntimeError("Excessive speech speed required")
    if tempo > 1:
        pieces = [subprocess.run(["ffmpeg","-v","error","-f","s16le","-ar","24000","-ac","1",
                    "-i","-","-af",f"atempo={tempo}","-f","s16le","-"],input=part,
                    capture_output=True,check=True).stdout for part in pieces]
    slack = length*24000-sum(len(p)//2 for p in pieces)
    if slack < 0:
        raise RuntimeError("Audio would be truncated")
    timeline = []
    pos = 0
    with wave.open("/tmp/narration.wav","wb") as wf:
        wf.setparams((1,2,24000,0,"NONE",""))
        for i,part in enumerate(pieces):
            gap = slack//len(pieces) + int(i<slack%len(pieces))
            timeline.append((pos/24000,len(part)/48000))
            wf.writeframes(part + bytes(2*gap))
            pos += len(part)//2 + gap
    if pos != length*24000:
        raise RuntimeError("Timeline does not match the requested duration")

    path="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    def fit(text,size,width):
        while size>15:
            font=ImageFont.truetype(path,size)
            if font.getlength(text)<=width:
                return font
            size-=2
        raise ValueError("Text would overflow")
    def stage_scale(scene):
        # Both endpoints bound the whole tween. Leave a clear band above the captions.
        bottom = 1
        for kind, _, *poses in scene["art"]:
            for xy in poses:
                extent = xy[1]+xy[2] if kind == "circle" else max(xy[1::2])
                bottom = max(bottom, extent)
        return min(1.0, h * .78 / (bottom * 2))

    def paint(scene, t, scale):
        im = Image.new("RGB", (w,h), scene["background"])
        d = ImageDraw.Draw(im)
        for kind, color, *poses in scene["art"]:
            coords = []
            for j, (a,b) in enumerate(zip(poses[0], poses[-1])):
                offset = (1-scale)*w/2 if j % 2 == 0 and not (kind == "circle" and j == 2) else 0
                coords.append(round(2*scale*(a+(b-a)*t)+offset))
            if kind == "circle":
                x,y,r=coords
                d.ellipse((x-r,y-r,x+r,y+r),fill=color)
            elif kind == "rect":
                d.rectangle(coords,fill=color)
            elif kind == "polygon":
                d.polygon(coords,fill=color)
            elif kind == "line":
                d.line(coords,fill=color,width=5)
        return im

    cmd=["ffmpeg","-v","error","-y","-f","rawvideo","-pix_fmt","rgb24","-s",f"{w}x{h}",
         "-framerate",str(rate),"-i","-","-i","/tmp/narration.wav","-map_metadata","-1",
         "-metadata","comment="+stamp,"-c:v","libx264","-threads","2","-preset","veryfast",
         "-crf","18","-pix_fmt","yuv420p","-c:a","aac","-b:a","128k","-ar","48000",
         "-af","highpass=f=80,afftdn=nf=-32:nr=10,loudnorm=I=-16:TP=-1.5:LRA=9",
         "-movflags","+faststart","/tmp/final.mp4"]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as encoder:
        for i,scene in enumerate(scenes):
            start,duration=timeline[i]
            end=timeline[i+1][0] if i+1<len(timeline) else length
            scale=stage_scale(scene)
            words=scene["line"].split()
            chunks=[]
            for j in range(0,len(words),3):
                caption=" ".join(words[j:j+3])
                chunks.append((caption,fit(caption,50 if portrait else 42,592 if portrait else 505)))
            for frame in range(round(start*rate),round(end*rate)):
                t=max(0,frame/rate-start)
                progress=min(1,t/(end-start))
                # Move individual layers in scene coordinates, keeping the camera fixed.
                img=paint(scene, progress*progress*(3-2*progress), scale)
                d=ImageDraw.Draw(img)
                idx=min(len(chunks)-1,int(t/duration*len(words))//3)
                label,font=chunks[idx]
                d.text((w//2,round(h*.84)),label,font=font,fill="white",
                       anchor="mm",stroke_width=4,stroke_fill="#121212")
                encoder.stdin.write(img.tobytes())
        encoder.stdin.close()
        if encoder.wait():
            raise RuntimeError("Video encoder failed")
    return Path("/tmp/final.mp4").read_bytes()


if __name__ == "__main__":
    cfg=setup_remote()
    import modal
    image=(modal.Image.debian_slim(python_version="3.12").apt_install("ffmpeg","fonts-dejavu-core")
           .pip_install("pillow==11.3.0"))
    app=modal.App("asvs-create-video-render")
    job=app.function(image=image,serialized=True,env={"AGENT_INSTRUCTIONS":cfg["instructions"]},
                     cpu=3,memory=2048,timeout=620,max_containers=1,retries=0,scaledown_window=5)(encode)
    stamp=fingerprint("story.json")+"-"+fingerprint("speech.zip")
    with app.run():
        data=job.remote(json.loads(Path("story.json").read_text()),Path("speech.zip").read_bytes(),stamp)
    Path("final.mp4").write_bytes(data)
