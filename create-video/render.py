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
    def weights(shot, t):
        """Engraved stone, copper and carnelian on an indigo ground."""
        from math import sin, cos, pi, sqrt
        import random
        rng = random.Random(18)
        ink, gold, ivory = '#091924', '#ffba59', '#fff1cb'
        im = Image.new('RGB', (720,1280), ink)
        d = ImageDraw.Draw(im)
        line, oval, poly = d.line, d.ellipse, d.polygon
        for y in range(1040):
            glow = max(0, 1-abs(y-540)/510)
            line((0,y,720,y),(9+int(12*glow),25+int(41*glow),36+int(40*glow)))
        for _ in range(1150):
            x,y = rng.randrange(720),rng.randrange(1000)
            d.point((x,y),'#436065')

        def text(x,y,label,size=52,color=ivory):
            d.text((x,y),str(label),anchor='mm',font=fit(str(label),size,620),fill=color)

        def ease(u):
            u = min(1,max(0,u))
            return u*u*(3-2*u)

        def bead(x,y,r):
            for dx,dy,k,c in [(0,0,1,'#712a24'),(0,-.1,.93,'#bf4021'),(-.1,-.2,.76,'#f66c30'),
                              (-.36,-.53,.24,'#ffcf83'),(.18,.04,.29,'#752620'),(.2,0,.2,ink)]:
                a,b,s=x+r*dx,y+r*dy,r*k
                oval((a-s,b-s,a+s,b+s),c)

        def rock(x,y,m,s=1,a=.59):
            # Rotate a square prism around its vertical axis. Match volume to mass.
            r=37*s*m**(1/3)
            corners=[(x+r*cos(a+i*pi/2),y-r*.57+r*.43*sin(a+i*pi/2)) for i in range(4)]
            for i in (1,0):
                left,right=corners[i+1],corners[i]
                def at(u,v):
                    return (left[0]*(1-u)+right[0]*u,left[1]*(1-u)+right[1]*u+r*1.15*v)
                poly([at(0,0),at(1,0),at(1,1),at(0,1)],['#516572','#cbb690'][i],ink,2)
                for j in range(23):
                    v=.06+.039*j
                    points=[at(u/18,v+.029*sin(u/4+j*.15)+.017*cos(u/2)) for u in range(19)]
                    dark,light={
                        1:(['#35434e','#856753'],['#849199','#f4ddb0']),
                        2:(['#603224','#a0532e'],['#b4744a','#f7c592']),
                        4:(['#163e43','#357775'],['#64989c','#a8d1bc']),
                        8:(['#3f3341','#876755'],['#a58680','#f1c49a'])
                    }[m]
                    c=(dark if (j+int(m))%7<4 else light)[i]
                    line(points,c,max(1,int(r*.024*(1+j%3))))
                # Broken mineral veins and small pits in the polished faces.
                grain=random.Random(i+int(m)*7)
                for j in range(int(r*1.6)):
                    u,v=grain.random(),grain.random()
                    x0,y0=at(u,v)
                    line((x0,y0,x0+grain.random()*r*.036,y0-1),grain.choice(['#3b3831','#fbdfb8','#886f59']),2)
                line([at(.02,.02),at(.02,.98),at(.98,.98)],'#cdb391',max(1,int(r*.016)))
            poly(corners,'#fae4bc',ink,2)
            for j in range(1,14):
                points=[]
                for k in (0,2):
                    p,q=corners[k],corners[k+1]
                    u=j/14 if k==0 else 1-j/14
                    points.append((p[0]*(1-u)+q[0]*u,p[1]*(1-u)+q[1]*u))
                line(points,'#ccaa7e',max(1,int(r*.012)))

        def town(y):
            for i in range(8):
                x=i*106-60
                top=y-[90,192,138,98,160,210,128,95][i]
                d.rectangle((x,top,x+106,y),'#ae5939')
                for j in range(0,y-top,18):
                    line((x,top+j,x+106,top+j),'#6f3930',2)
                    for k in range(j%36,106,36):
                        line((x+k,top+j,x+k,top+j+17),'#753c2e',2)
                d.rectangle((x+71,top,x+106,y),'#60312b')
                d.rectangle((x+22,top+30,x+46,top+67),ink)
                line((x,top,x+70,top),gold,5)

        def balance(tilt, masses, fill, pair=None):
            cx,cy=360,410
            line((360,270,360,900),'#854323',25)
            line((355,270,355,900),gold,5)
            poly([(260,918),(460,918),(380,840),(340,840)],'#ba642c')
            line((247,918,474,918),gold,8)
            for side in (-1,1):
                x,y=cx+side*180*cos(tilt),cy+side*180*sin(tilt)
                line((cx,cy,x,y),'#ab5326',22)
                line((cx,cy-8,x,y-8),gold,5)
                oval((x-15,y-15,x+15,y+15),gold,ink,3)
                base=y+327
                for dx in (-144,0,144):
                    line((x,y,x+dx,base),'#efb765',4)
                oval((x-145,base-23,x+145,base+23),'#74301f',gold,4)
                if pair:
                    if side < 0:
                        rock(x,base-107,pair*2,1.7)
                    else:
                        rock(x-71,base-63,pair,1.27)
                        rock(x+71,base-63-191*(1-fill),pair,1.27)
                elif side<0 and shot in (14,19):
                    for j,m in enumerate(masses):
                        rock(x,base-[76,192,276][j],m,1.32,.76)
                elif side<0:
                    for j,m in enumerate(masses):
                        z=[-77,24,101,61][j]
                        fall = 0
                        if shot in (2,11,14,16,17):
                            fall = 194*(1-ease((load-j*.16)*3.1))
                        rock(x+z,base-[55,45,30,117][j]-fall,m,.94)
                else:
                    count = sum(masses) if shot in (16,17) else 13
                    for j in range(count):
                        row=0 if j<5 else 1 if j<9 else 2 if j<12 else 3 if j<14 else 4
                        k=j-[0,5,9,12,14][row]
                        drop=224*(1-ease((fill*18-j)/5))
                        if drop<222:
                            bead(x+(k-(4-row)/2)*53,base-23-row*46-drop,28)
                d.pieslice((x-148,base-70,x+148,base+70),0,180,'#ce692a')
                for j in range(5):
                    d.arc((x-147,base-70+j*6,x+147,base+70-j*6),8,172,gold,2)
                line((x-148,base,x+148,base),'#ffdd88',7)
            for r,c in [(32,ink),(26,gold),(17,'#873e1d'),(7,ivory)]:
                oval((360-r,410-r,360+r,410+r),c)

        load = min(1, t*2)
        if shot in (0,1,2,14,19):
            # Fired brick courses and inset beadwork along the foot of the scale.
            for row in range(3):
                for j in range(-1,10):
                    x=j*84+row%2*42
                    y=933+row*23
                    d.rectangle((x,y,x+79,y+19),['#8f492b','#693827','#4d3025'][row])
                    line((x,y,x+79,y),'#dc8752',2)
            for j in range(11):
                bead(52+j*61,963+14*cos(j*.85+3*t),13)
        if shot==0:
            text(360,153,'13 units?',90,gold)
            for j,m in enumerate([1,2,4,8]):
                x=112+161*j
                rock(x,336+16*sin(t*6+j),m,1.24,.5+.58*t)
                text(x,487,m,55,gold)
            # A pile scatters into eight, four and one.
            for j in range(13):
                row=0 if j<5 else 1 if j<9 else 2 if j<12 else 3
                k=j-[0,5,9,12][row]
                x=360+(k-(4-row)/2)*99
                y=850-row*89
                u=ease((t-.012*j)*5)
                dest= [(124+79*(j%4),628+87*(j//4)) if j<8 else
                       (505+80*(j%2),628+87*((j-8)//2)) if j<12 else (360,861)][0]
                bead(x+(dest[0]-x)*u,y+(dest[1]-y)*u,51-13*u)
        elif shot==11:
            text(360,147,'13 − 8 = 5',78,gold)
            for j in range(13):
                x,y=(134+145*(j%4),304+112*(j//4)) if j<8 else (132+113*(j-8),858)
                bead(x,y,49)
            u=ease(t*1.85)
            d.rounded_rectangle((58,237,646,484),52,outline=gold,width=5)
            rock(360,635,8,1.53,.48+.41*t)
            for j in range(8):
                x=134+145*(j%4)
                y=304+112*(j//4)
                r=48*ease(10*u-j)
                if r>1:
                    oval((x-r,y-r,x+r,y+r),ink,gold,3)
        elif shot==12:
            text(360,152,'5 = ?',83,gold)
            for j in range(5):
                bead(132+113*j,318,50)
            for j,m in enumerate([1,2,4]):
                x=151+202*j
                y=638+(136 if m==2 else -68)*ease(t*1.5)
                r=56*m**(1/3)
                d.rounded_rectangle((x-r,y-r,x+r,y+r),10,['#bbb19a','#bc713a','#6aaa9f'][j],gold if m!=2 else ink,4)
                for k in range(9):
                    v=y-r*.8+k*r*.2
                    line([(x-r+6+i*(2*r-12)/20,v+5*sin(i*.4+t*3+k*.3)) for i in range(21)],ink,3)
                text(x,y+r+54,m,54,gold)
        elif shot==13:
            n=1+int(t>.28)+int(t>.62)
            text(360,149,['8','8 + 4 = 12','8 + 4 + 1 = 13'][n-1],64,gold)
            for j,m in enumerate([8,4,1]):
                y=330+243*j
                u=ease((t-[0,.28,.62][j])*6)
                if u>0:
                    rock(153,y-55*(1-u),m,1.37*u,.7)
                for k in range(m):
                    x=321+(k%4)*88
                    b=y+((k//4)*87-43 if m==8 else 0)
                    oval((x-39,b-39,x+39,b+39),ink,'#729498',3)
                    q=ease(u*(m+1)-k)
                    if q>0:
                        bead(x,b,38*q)
        elif shot in (2,14,19):
            title={2:'One side only',11:'13 − 8 = 5',14:'8 + 4 + 1 = 13',19:'13 units'}[shot]
            text(360,169,title,65,gold)
            angle={2:.25-.53*t,11:.32-.2*t,
                   14:-.34*(1-t)+.05*sin(12*t)*(1-t),19:.23*sin(t*9)*(1-t)}[shot]
            masses={2:[8,4,1,2],11:[8],14:[8,4,1],19:[8,4,1]}[shot]
            balance(angle,masses,ease((t-.31)*1.5) if shot==14 else 1)
        elif shot == 8:
            unit = 2**min(2,int(t*3))
            phase = ease((t*3 % 1)*1.45)
            text(360,166,f'{unit*2} = {unit} + {unit}',76,gold)
            balance(-.31*(1-phase),[],phase,unit)
        elif shot in (3,18):
            text(360,163,'Lothal · Gujarat' if shot==3 else 'Across the region',57)
            if shot==3:
                text(360,244,'c. 2400 BCE',39,gold)
            oval((145,340-90*t,575,770-90*t),'#ff9240')
            town(720)
            if shot==3:
                for i in range(23):
                    bead(35*i-45,808+70*sin(i/5+t*4),23)
            else:
                for i in range(20):
                    x=(i*171-300*t)%820-80
                    line((x,740+11*i,x+93,740+11*i),'#539190',4)
                x=145+415*t
                poly([(x-170,767),(x+170,767),(x+107,829),(x-108,829)],'#bc6434',gold,4)
                for j in range(4):
                    rock(x-90+j*54,741,2**j,.45)
        elif shot in (4,5,7):
            for i in range(70,341,45):
                r=i+18*t
                d.arc((360-r,553-r,360+r,553+r),35+90*t,333+90*t,'#597b7a',2)
            if shot==5:
                text(360,157,'Banded chert',58,gold)
                for j in range(9):
                    line((j*90,330,j*90,960),'#436065',2)
                    line((0,330+j*78,720,330+j*78),'#436065',2)
            if shot==4:
                # Bonded courses under a single excavated weight, with raking light.
                for j in range(17):
                    for k in range(-1,5):
                        x=k*214+(j%2)*107
                        y=55+j*56
                        clay=rng.choice(['#8a432d','#88412f','#9e5030','#763e31'])
                        d.rounded_rectangle((x,y,x+209,y+52),5,clay)
                        line((x+4,y+3,x+205,y+3),'#c57951',3)
                        for _ in range(24):
                            u,v=rng.randrange(9,193),rng.randrange(5,49)
                            line((x+u,y+v,x+u+6,y+v),'#693622',2)
                oval((65,645,691,831),'#49251e')
                rock(348,539,1,7.1,.37+.58*t)
            elif shot==5:
                rock(360,544,1,6.5,.23+t)
            else:
                rock(360,550,1,6.4,.11+1.29*t)
            if shot==7:
                text(360,168,'1 unit',80,gold)
                d.arc((83,276,637,830),0,360,gold,9)
                line((549,755,688,913),gold,29)
        elif shot==1:
            text(360,148,'Indus weights',59,gold)
            for j,m in enumerate([1,2,4,8]):
                # Independent lanes keep every label clear throughout the entrance.
                y=296+174*j
                x=149+107*j
                q=ease(t*3.8-j*.76)
                r=37*1.42*m**(1/3)
                base=y+.84*r
                d.rounded_rectangle((x-110,base,x+110,base+16),6,'#984522',gold,3)
                if q>0:
                    rock(x,y-27*(1-q),m,1.42*q,.45+.27*q)
                    text(574 if j<2 else 144,y,m,64,gold)
        elif shot in (6,15):
            for j,m in enumerate([1,2,4,8]):
                y=181+j*209
                x=249+(1-t)*(-1)**j*95 if shot==6 else 249
                d.line((92,y+103,632,y+103),'#51706e',2)
                q=1-ease(t*1.55) if shot==15 and m==8 else 1
                if q>.05:
                    rock(x,y,m,1.52*q,.33+.65*t)
                    text(553,y,m,max(18,int(82*q)),gold)
        elif shot==10:
            rock(339,678,1,5.1,.16+t*1.2)
            for j in reversed(range(26)):
                a=j*.26+3*t
                r=248+j*5.7
                bead(339+r*cos(a),623+1.18*r*sin(a),35+j*.24)
        elif shot in (16,17):
            first, count = (1,7) if shot == 16 else (8,8)
            u = min(count-.001,t*count)
            n = first+int(u)
            load = u-int(u)
            masses = [m for m in (8,4,2,1) if m&n]
            text(360,162,' + '.join(map(str,masses))+' = '+str(n) if len(masses)>1 else str(n),63,gold)
            balance(.19*(1-ease(load*1.55)),masses,1)
        else:
            vals=[1,2,4] if shot==12 else [1,2,4,8]
            if shot==9:
                text(360,223,'Harappa')
                text(360,623,'Mohenjo-daro')
            if shot==12:
                text(360,214,'5 = ?',83,gold)
            for j,m in enumerate(vals):
                x=360+(j-(len(vals)-1)/2)*154
                y=553
                if shot==9:
                    rock(x,410,m,1,.45+t*.5)
                    text(x,531,m,43,gold)
                    y=800
                if shot==12 and m!=2:
                    y-=146*t
                    oval((x-86,y-86,x+86,y+86),outline=gold,width=4)
                rock(x,y,m,1.03,.35+t*.55)
                text(x,y+133,m,49,gold)
        return im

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
            scale=stage_scale(scene) if "art" in scene else None
            words=scene["line"].split()
            chunks=[]
            for j in range(0,len(words),3):
                caption=" ".join(words[j:j+3])
                chunks.append((caption,fit(caption,50 if portrait else 42,592 if portrait else 505)))
            for frame in range(round(start*rate),round(end*rate)):
                t=max(0,frame/rate-start)
                progress=min(1,t/(end-start))
                # Move individual layers in scene coordinates, keeping the camera fixed.
                img=(paint(scene, progress*progress*(3-2*progress), scale) if scale else weights(scene["shot"], progress))
                d=ImageDraw.Draw(img)
                if scale is None:
                    d.rectangle((0,1000,720,1280),'#091924')
                idx=min(len(chunks)-1,int(t/duration*len(words))//3)
                label,font=chunks[idx]
                d.text((w//2,round(h*(.84 if scale else .82))),label,font=font,fill="white",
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
