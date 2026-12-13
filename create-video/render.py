"""Render only the approved story and owner speech. All encoding runs remotely."""
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from provider import fingerprint, setup_remote


def check_layout(layout):
    from observations import observe
    from lessons import records
    with observe("Are captions fixed and clear of the scale?",rules=[r["id"] for r in records() if r["kind"]=="layout"]) as row:
        y=layout["y"]
        row["evidence"]=f"Caption centers {min(y)}–{max(y)} px · target font {layout['font']} px · stage width {layout['width']} px"
        clearance=min(y)-layout.get("tray_y",966)-40-layout["font"]//2
        row["evidence"]+=f" · tray clearance {clearance}px"
        if "radius" in layout:
            # Linear travel and radius mean the extrema occur at the endpoints.
            top=min(layout["center"]-layout["lift"]-.47*layout["radius"], layout["center"]-layout["radius"])
            row["evidence"]+=f" · stone top ≥ {top:.0f}px"
            if top<194 or layout["radius"]>330:
                raise SystemExit("LOOPBACK[Code] Keep the moving stone inside the pan shot below the counter")
        if layout.get("inset",24)<20 or layout.get("counter",134)>140:
            raise SystemExit("LOOPBACK[Code] The scale or counter crosses the safe margin")
        if clearance < 90:
            raise SystemExit("LOOPBACK[Code] Leave at least 90px between the tray labels and captions")
        if len(set(y))!=1 or not 1048<=y[0]<=1072 or layout["font"]<60 or layout["width"]!=720:
            raise SystemExit("LOOPBACK[Code] Keep a single caption band below the full-width stage")


def check_coverage(story,layout,speech):
    from observations import observe
    from lessons import records
    import io,wave,zipfile
    with observe("Does the wide balance view stay below 40% of screen time?",rules=[r["id"] for r in records() if r["kind"]=="coverage"]) as row:
        durations=[]
        with zipfile.ZipFile(speech) as z:
            for i in range(len(story["scenes"])):
                with wave.open(io.BytesIO(z.read(f"{i:03d}.wav"))) as f:
                    durations.append(f.getnframes()/f.getframerate())
        gap=(story["length"]-sum(durations))/len(durations)
        fractions={0:1,1:1,5:1,6:1,7:.52,9:1,10:0,11:0,12:0,13:0,14:1,15:1,16:.52,17:1,19:1}
        wide=sum((durations[i]+gap)*frac for i,frac in fractions.items() if i not in layout["macro"])
        row["evidence"]=f"Planned wide shots {wide:.1f}s of {story['length']}s, using recorded scene lengths"
        if wide>=.4*story["length"]:
            raise SystemExit("LOOPBACK[Code] Vary repeated wide shots. "+row["evidence"])
        return wide


def check_reveal(layout):
    """One schedule drives the choice highlights and the transfer onto the pan."""
    from observations import observe
    with observe("Can the viewer answer before the weights move?") as row:
        answer=layout["answer"]
        four,one=layout["moves"][1:]
        row["evidence"]=f"Answer at shot {answer}, four moves at {four}, one at {one}"
        if answer!=13 or not answer<=four<one<=14-.54:
            raise SystemExit("LOOPBACK[Code] Keep the three choices neutral until the answer, then land both weights before the cut")


def purchase_timing():
    return dict(answer=13,moves=(11.04,13.03,13.35))


def encode(story, speech, stamp,layout, selected=None):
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
    sale=story.get("sale",dict(rows=3,per_row=4,weights=[8,4,1],opening=12,missing=1))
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

    mix={}
    if selected is None and "shot" in scenes[0]:
        # Original resonances at the bead release and pan impacts.
        import array
        with wave.open("/tmp/narration.wav","rb") as wf:
            samples=array.array("h",wf.readframes(wf.getnframes()))
        # A plucked pentatonic motif with a two-beat response and low drum.
        import numpy as np
        sr=24000
        music=np.zeros(len(samples),dtype=np.float32)
        def pluck(start,freq,amp,decay,drum=False):
            offset=round(start*sr)
            n=min(len(music)-offset,round(3*sr))
            if n<=0: return
            x=np.arange(n)/sr
            p=2*math.pi*freq*x
            if drum:
                wavelet=np.sin(p+6*(1-np.exp(-48*x)))
            else:
                wavelet=np.sin(p)+.46*np.sin(2.002*p+.2)+.22*np.sin(3.01*p)*np.exp(-4*x)
            music[offset:offset+n]+=amp*wavelet*np.exp(-decay*x)*(1-np.exp(-300*x))
        pulse=60/88
        motif=[0,7,12,14,15,14,7,5,0,3,7,12,10,7,5,3]
        for i in range(int(length/pulse)):
            sec=i*pulse
            root=[146.83,130.81,110,130.81][(i//8)%4]
            if i%4==0:
                pluck(sec,root*.5,690,1.55)
            if i%4 in (0,3):
                pluck(sec,85,780,12,True)
            if i%8 not in (3,6):
                pitch=146.83*2**(motif[i%16]/12)
                pluck(sec,pitch,650,3.4)
                pluck(sec+.215,pitch*2,163,4)
            if i%8==5: pluck(sec+pulse*.5,440,340,6)
        n=np.arange(len(music))/sr
        duck=np.ones_like(music)
        for start,spoken in timeline:
            duck-=.42*np.clip(np.minimum((n-start+.12)/.12,(start+spoken+.25-n)/.25),0,1)
        music*=2.28*np.clip(duck,.52,1)*np.clip((length-n)/1.25,0,1)
        # Clean speech before adding the score, so rests never mute the instruments.
        cleaned=subprocess.run(["ffmpeg","-v","error","-f","s16le","-ar","24000","-ac","1","-i","-",
            "-af","highpass=f=85,afftdn=nf=-36:nr=17:gs=5,agate=threshold=0.020:ratio=3:attack=4:release=160:range=0.07",
            "-f","s16le","-"],input=samples.tobytes(),capture_output=True,check=True).stdout
        voice=np.frombuffer(cleaned,dtype="<i2").astype(np.float32)
        if len(voice)!=len(samples): raise ValueError("Noise reduction changed duration")
        bed_db=float(20*np.log10(np.sqrt(np.mean(music**2))/32768))
        speech_db=float(20*np.log10(np.sqrt(np.mean(voice**2))/32768))
        if not 12<speech_db-bed_db<27:
            raise ValueError("Music bed is outside the narration mix range")
        mixed=np.clip(voice+music,-32100,32100).astype('<i2')
        samples=array.array("h",mixed.tobytes())
        mix=dict(music_db=round(bed_db,2),narration_db=round(speech_db,2),gap_db=round(speech_db-bed_db,2))
        for shot,phase,pitch in [(0,.54,1350),(1,.83,1050),(5,.18,213),(6,.56,506),
                                 (8,.18,335),(8,.51,391),(8,.84,447),(11,.1,187),
                                 (13,.4,392),(13,.73,659),(14,.86,528),(19,.74,1350)]:
            start=timeline[shot][0]
            end=timeline[shot+1][0] if shot+1<len(timeline) else length
            pos=round((start+phase*(end-start))*24000)
            for k in range(min(18000,len(samples)-pos)):
                u=k/24000
                hit=sum(math.sin(2*math.pi*pitch*h*u)/h for h in (1,2.71,4.2))
                samples[pos+k]=max(-32000,min(32000,samples[pos+k]+int(780*hit*math.exp(-9*u))))
        with wave.open("/tmp/narration.wav","wb") as wf:
            wf.setparams((1,2,24000,0,"NONE",""))
            wf.writeframes(samples.tobytes())
    path="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    def fit(text,size,width,typeface=path):
        while size>15:
            font=ImageFont.truetype(typeface,size)
            if font.getlength(text)<=width:
                return font
            size-=2
        raise ValueError("Text would overflow")
    from functools import lru_cache
    from PIL import ImageFilter
    import random
    @lru_cache(maxsize=2)
    def gem(red):
        # Lit, drilled carnelian. The rim catches a narrow backlight.
        r=242
        tex=Image.new("RGBA",(2*r,2*r))
        pixels=tex.load()
        rng=random.Random(97)
        for i in range(2*r):
            for j in range(2*r):
                x,y=i/r-1,j/r-1
                if x*x+y*y>=1: continue
                z=math.sqrt(1-x*x-y*y)
                bore=math.hypot(x-.13,y+.03)
                if bore<.15: continue
                l=max(0,.64*z-.45*x-.62*y)
                band=math.sin(23*y+5*x+4*z+math.sin(14*x))
                fire=math.exp(-((z-.42)/.24)**2)*max(0,y+.36)
                glare=220*max(0,.81*z-.34*x-.48*y)**110
                value=(.19+.74*l+.72*fire+.10*band+rng.gauss(0,.03))*min(1,.35+(bore-.15)*13)
                edge=185*(1-z)**4+glare
                pixels[i,j]=tuple(min(255,max(0,int(c*value+edge))) for c in ((255,54,12) if red else (219,160,95)))+(255,)
        return tex

    @lru_cache(maxsize=60)
    def small_gem(size,red):
        return gem(red).resize((size,size),Image.Resampling.BILINEAR)

    @lru_cache(maxsize=1)
    def workshop():
        from PIL import ImageChops
        base=Image.new('RGB',(720,1280),'#0b0c13')
        d=ImageDraw.Draw(base)
        for r in range(950,0,-3):
            u=(1-r/950)**2
            d.ellipse((94-r,284-r,94+r,284+r),(int(12+143*u),int(14+73*u),int(19+22*u)))
        rng=random.Random(64)
        for i in range(170):
            x,y=rng.randrange(720),rng.randrange(970)
            r=rng.randrange(2,20)
            d.ellipse((x-r,y-r,x+r,y+r),rng.choice(['#654127','#ad6030','#38231f']))
        base=base.filter(ImageFilter.GaussianBlur(16))
        noise=Image.effect_noise(base.size,6).convert('RGB')
        return ImageChops.add(base,noise,offset=-128)

    @lru_cache(maxsize=1)
    def midnight():
        import numpy as np
        yy,xx=np.mgrid[0:1280,0:720]
        glow=np.exp(-((xx-342)/402)**2-((yy-420)/441)**2)
        sky=np.array([6,13,25])+glow[:,:,None]*np.array([14,53,60])
        grain=np.random.default_rng(12).normal(0,1.7,glow.shape)
        return Image.fromarray(np.clip(sky+grain[:,:,None],0,255).astype("uint8"))

    @lru_cache(maxsize=1)
    def dusk():
        # Reconstructed mud-brick roofline and the stepped face of the citadel.
        import numpy as np
        y,x=np.mgrid[0:1280,0:720]
        haze=np.exp(-((y-424)/402)**2)
        glow=np.exp(-((x-521)/294)**2-((y-381)/310)**2)
        shade=np.array([11,17,29])+haze[:,:,None]*np.array([92,30,17])+glow[:,:,None]*np.array([142,99,47])
        noise=np.random.default_rng(7).normal(0,2,haze.shape)
        sky=Image.fromarray(np.clip(shade+noise[:,:,None],0,255).astype("uint8"))
        brush=ImageDraw.Draw(sky)
        brush.ellipse((378,207,632,461),"#ecad60")
        rng=random.Random(684)
        for i in range(3):
            x0=-60
            while x0<720:
                bw=rng.randrange(70,178)
                roof=444+i*128-rng.randint(0,105)
                face=["#994e35","#66372f","#352633"][i]
                side=["#88432d","#492c2a","#271e29"][i]
                brush.rectangle((x0,roof,x0+bw,961),face)
                brush.polygon([(x0,roof),(x0+22,roof-14),(x0+bw+22,roof-14),(x0+bw,roof)],"#b0643b")
                brush.polygon([(x0+bw,roof),(x0+bw+22,roof-14),(x0+bw+22,961),(x0+bw,961)],side)
                for k in range(4):
                    brush.rectangle((x0+12+k*12,roof+21,x0+16+k*12,roof+30),side)
                brush.rectangle((x0+21,roof+57,x0+41,roof+113),side)
                for k in range(11):
                    brush.line((x0,roof+12*k,x0+bw,roof+12*k),side,1)
                x0+=bw+21
        sky=sky.filter(ImageFilter.GaussianBlur(2.2))
        fade=Image.fromarray(np.clip((y-582)*.65,0,255).astype("uint8"))
        return Image.composite(midnight(),sky,fade)

    def weights(shot, t):
        """Engraved stone, copper and carnelian on an indigo ground."""
        from math import sin, cos, pi, sqrt
        import random
        rng = random.Random(18)
        ink, gold, ivory = '#091924', '#ffba59', '#fff1cb'
        im=workshop().copy()
        if story.get('palette')=='midnight':
            im=midnight().copy()
        if shot in (0,2,3,4,17,19):
            im=dusk().copy()
        d=ImageDraw.Draw(im)
        line, oval, poly = d.line, d.ellipse, d.polygon
        for j in range(0 if shot in (0,1,19) else 28):
            x=(rng.random()*720+t*(15+j%22))%720
            y=(rng.random()*1000-t*(45+j%53))%1000
            rad=1.2 if j%6 else 2
            oval((x-rad,y-rad,x+rad,y+rad),'#ac7341' if j%4 else '#6c4d37')

        def text(x,y,label,size=52,color=ivory):
            d.text((x,y),str(label),anchor='mm',font=fit(str(label),size,620),fill=color)

        def ease(u):
            u = min(1,max(0,u))
            return u*u*(3-2*u)

        def bead(x,y,r,red=None):
            tex=small_gem(max(2,round(2*r)),shot not in (0,1,19) if red is None else red)
            im.paste(tex,(round(x-r),round(y-r)),tex)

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

        def balance(tilt, masses, fill, pair=None):
            cx,cy=360,410
            if 10<=shot<=14: cy-=50
            line((360,cy-140,360,900),'#854323',25)
            line((355,cy-140,355,900),gold,5)
            poly([(260,918),(460,918),(380,840),(340,840)],'#ba642c')
            line((247,918,474,918),gold,8)
            # Cast-bronze hub, with the zero mark above the beam.
            for k in range(-6,7):
                a=k*.065
                line((360+102*sin(a),cy-102*cos(a),360+119*sin(a),cy-119*cos(a)),gold if k else ivory,3 if k else 6)
            poly([(349,cy-2),(371,cy-2),(360+101*sin(tilt),cy-101*cos(tilt))],ivory)
            for side in (-1,1):
                x,y=cx+side*195*cos(tilt),cy+side*195*sin(tilt)
                line((cx,cy,x,y),'#ab5326',22)
                line((cx,cy-8,x,y-8),gold,5)
                oval((x-15,y-15,x+15,y+15),gold,ink,3)
                base=y+327+(50 if 10<=shot<=14 else 0)
                for dx in (-144,0,144):
                    line((x,y,x+dx,base),'#efb765',4)
                oval((x-145,base-23,x+145,base+23),'#74301f',gold,4)
                if pair:
                    if side < 0:
                        rock(x,base-107-(160*(1-ease(3*t)) if shot==4 else 0),pair*2,1.7)
                    else:
                        rock(x-71,base-63-(160*(1-ease(3*t)) if shot==4 else 0),pair,1.27)
                        if shot not in (4,5):
                            rock(x+71,base-63-191*(1-fill),pair,1.27)
                elif side<0 and shot in (0,1,15,16,17,19):
                    for j,m in enumerate(masses):
                        fall=-(1-load)*312 if j==2 and shot in (15,17) else 0
                        rock(x,base-[76,192,276][j]-fall,m,1.32,.76)
                elif side<0:
                    for j,m in enumerate(masses):
                        z=[-77,24,101,61][j]
                        fall = 530*ease(1.6*t) if shot==15 and j==0 else 0
                        if shot in (16,17,18):
                            fall = 194*(1-ease((load-j*.16)*3.1))
                        rock(x+z,base-[55,45,30,117][j]-fall,m,.94)
                else:
                    count = sale["opening"] if shot in (0,1) else sale["rows"]*sale["per_row"] if shot in (14,15,16,17,19) else 10
                    for j in range(count):
                        row=j//sale["per_row"]
                        k=j%sale["per_row"]
                        drop=224*(1-ease((fill*(count+5)-j)/5))
                        if drop<222:
                            bead(x+(k-1.5)*53,base-23-row*50-drop,26,False)
                    if count==12 and fill>.95 and shot not in (0,1):
                        oval((x-25,base-194,x+25,base-144),None,ivory,3)
                d.pieslice((x-148,base-70,x+148,base+70),0,180,'#ce692a')
                for k in range(-147,148):
                    z=math.sqrt(1-(k/148)**2)
                    f=.22+.52*z+.6*math.exp(-((k+52)/32)**2)+.33*math.exp(-((k-95)/13)**2)
                    line((x+k,base,x+k,base+68*z),(min(255,int(214*f)),int(122*f),int(48*f)),1)
                for j in range(5):
                    d.arc((x-147,base-70+j*6,x+147,base+70-j*6),8,172,gold,2)
                line((x-148,base,x+148,base),'#ffdd88',7)
                if shot in (6,7,8,9):
                    if pair:
                        value=pair*2 if side<0 or fill>.85 else pair
                    elif shot==9:
                        value=8 if side<0 else min(8,int(t*11))
                    else:
                        value=sum(masses) if side<0 or shot!=13 else None
                    if value:
                        text(x,base+102,value,53,gold)
            for r,c in [(32,ink),(26,gold),(17,'#873e1d'),(7,ivory)]:
                oval((360-r,cy-r,360+r,cy+r),c)

        def close_pan(base):
            # Macro angle on the contents, with both sling ends continuing
            # off the top edge and the entire lip in view.
            for x in (60,660):
                line((360,-180,x,base),gold,7)
                line((360,-180,x+4,base),ivory,2)
            oval((60,base-62,660,base+62),"#5f2d17",gold,7)
        def rim(base):
            d.pieslice((60,base-137,660,base+137),0,180,"#ac5228")
            for k in range(0,103,9):
                d.arc((60,base-141+k,660,base+137-k),0,180,gold if k%2 else "#d87833",4)
            line((59,base,661,base),gold,12)
        if shot==1:
            # Plan view of the pan. Thirteen individual sockets surround the inscription.
            for r,c in [(351,ink),(347,gold),(335,"#693119"),(312,"#dd9850"),(302,"#38251d"),(234,"#96542a"),(207,ink),(199,gold),(193,"#102231")]:
                oval((360-r,524-r,360+r,524+r),c)
            for j in range(156):
                a=j*pi/78
                line((360+315*cos(a),524+315*sin(a),360+328*cos(a),524+328*sin(a)),"#693119",4)
            for j in range(13):
                a=2*pi*j/13-pi/2+.27*(1-ease(1.7*t))
                x,y=360+260*cos(a),524+260*sin(a)
                oval((x-59,y-59,x+59,y+59),ink,ivory if not j else "#d58a44",4)
                if j: bead(x,y,53,False)
                else:
                    r=48+15*sin(3*pi*t)
                    oval((x-r,y-r,x+r,y+r),None,"#fc573d",6)
            text(360,437,"13",122,gold)
            text(360,547,"≠",72,ivory)
            text(360,635,"12",106,gold)
            return im
        if shot==9:
            # Compare the volume of the large cube to two columns of four.
            count=min(8,int(11*t))
            text(360,101,str(count)+" / 8",117,gold)
            for j in range(8):
                x=220+280*(j%2)
                y=862-185*(j//2)
                q=ease(11*t-j)
                if q:
                    rock(x,y,1,2.86*(.25+.75*q),.76-.49*(1-q))
            return im
        if shot in (11,13) or (shot==10 and t>=.68):
            # Overhead bronze selector. Each stone moves from the graduated rack
            # to its own physical position on the weighing pan.
            beat=shot+t
            drops=[ease((beat-start)/.54) for start in layout["moves"]]
            total=sum(m for m,u in zip((8,4,1),drops) if u>.93)
            ypan=811+35*drops[0]+23*drops[1]+14*drops[2]
            # A fitted rack to the left of a hanging pan.
            d.rounded_rectangle((41,57,269,968),106,"#091b25","#b27138",7)
            d.rounded_rectangle((53,70,256,955),99,None,"#cb9953",2)
            for x in (294,674):
                line((484,243,x,ypan),gold,7)
                line((484,243,x+3,ypan),ivory,2)
            for r,c in [(132,"#804a24"),(122,gold),(116,"#593624"),(101,ink)]:
                oval((484-r,176-r,484+r,176+r),c)
            for k in range(48):
                a=k*pi/24
                line((484+106*cos(a),176+106*sin(a),484+118*cos(a),176+118*sin(a)),ivory,3)
            text(484,174,"13",layout["counter"],gold)
            oval((294,ypan-46,674,ypan+46),"#753b1d",gold,6)
            for j,m in enumerate((1,2,4,8)):
                u={1:drops[2],2:0,4:drops[1],8:drops[0]}[m]
                x0=155
                y0=[189,371,572,layout["tray_y"]][j]
                x1=484
                y1=ypan-{8:129,4:339,1:505,2:0}[m]
                oval((x0-68,y0-68,x0+68,y0+68),"#061520","#554736",3)
                x=x0*(1-u)+x1*u
                y=y0*(1-u)+y1*u-64*sin(u*pi)
                rock(x,y,m,1.51+.35*u,.73)
                oval((x-43,y-43,x+43,y+43),ink,gold if shot>=layout["answer"] and m!=2 else ivory,4)
                text(x,y,m,63,gold if shot>=layout["answer"] and m!=2 else ivory)
            d.pieslice((287,ypan-121,681,ypan+121),0,180,"#a65429")
            for j in range(4):
                d.arc((287,ypan-121+5*j,681,ypan+121-5*j),0,180,gold,3)
            line((287,ypan,681,ypan),gold,9)
            text(484,ypan+47,str(total),85,ivory)
            return im
        if shot in layout["macro"]:
            # Open brass pan with the actual objects filling the portrait.
            base=746-(75*ease((t-.6)*3) if shot==14 else 86*ease((t-.54)*2.3))
            close_pan(base)
            if shot==14:
                count=min(12,int(t*18))
                for j in range(12):
                    y=base-61-119*(j//4)
                    x=180+120*(j%4)
                    v=ease(t*18-j)
                    if v: bead(x,y-813*(1-v),60,False)
                if count==12:
                    oval((301,base-477,419,base-359),None,ivory,6)
                label="13 ?"
            elif shot==15:
                u=ease((t-.40)*2.65)
                rock(360,base-131,8,1.94,.72)
                rock(360,base-352,4,1.94,.72)
                rock(360+470*u,base-508-165*sin(pi*u),1,1.94,.72+u)
                label="13 − 1"
            rim(base)
            d.rounded_rectangle((157,874,563,980),50,"#683217",gold,6)
            text(360,923,label,83,ivory)
            return im

        phase = 0.0
        load = min(1, t*2)
        if shot in (0,1,19):
            # Hold both complete pans in frame as the missing unit falls.
            u=ease((t-.38)*2.8) if shot==19 else 1 if shot==1 else 1-ease((t-.04)*2.0)
            angle=story.get("swing",.27)
            tilt=-angle*(1-u) if shot==19 else -angle*ease(5*t) if shot==0 else -angle
            balance(tilt,sale["weights"],1)
            bx=360+195*cos(tilt)
            by=410+195*sin(tilt)+327-166
            if shot==19:
                if u>.95: text(360,137,"13 = 13",119,gold)
                x=bx+110*(1-u)
                y=by-3-300*(1-u)
                r=31+28*(1-u)
            else:
                v=1-u
                x=bx-25+92*sin(v*pi)-111*v
                y=by-75-67*sin(v*pi)+(916-by+75)*v*v
                r=48+7*v
                if shot==0 and t>.54:
                    b=(t-.54)/.46
                    x+=96*ease(b)
                    y-=66*abs(sin(3*pi*b))*math.exp(-3*b)
                if shot==0:
                    oval((x-53,965,x+53,977),'#060e1b')
                if shot==1:
                    x+=96+400*ease(t*1.65)
                    y=916
                    text(360,135,"13  ≠  12",132,gold)
            piece=small_gem(round(2*r),True).rotate(-235*t,resample=Image.Resampling.BILINEAR)
            im.paste(piece,(round(x-r),round(y-r)),piece)
            return im
        elif shot==2:
            # Travel along the mineral veins to reveal a single polished cube.
            q=ease(t)
            rock(360,561,1,8.75+1.4*q,.24+.52*q)

            text(360,94,"Indus Valley",74,gold)
        elif shot in (5,6,7):
            phase=0 if shot==5 else ease((t-.08)*1.9) if shot==6 else 1
            tilt=-.39*(1-phase)*(ease(t*2.4) if shot==5 else 1)+.046*sin(24*t)*(1-t)
            balance(tilt,[],phase,story.get("pairs",[[2,1],[2,1]])[1][1])

        elif shot==12:
            # Three equally lit choices in the rack and two open sockets.
            text(360,106,"13 − 8 = 5",107,gold)
            d.rounded_rectangle((59,207,337,965),115,"#071521","#c88649",9)
            d.rounded_rectangle((73,221,323,951),101,None,"#ffe1a1",2)
            for j,m in enumerate((1,2,4)):
                x,y=198,341+j*236
                rock(x,y,m,2.14,.67+.2*t)
                oval((x-50,y-50,x+50,y+50),ink,gold,4)
                text(x,y,m,78,ivory)
            for y in (396,786):
                for r,c in ((136,"#824425"),(128,gold),(119,"#582e26"),(104,ink)):
                    oval((515-r,y-r,515+r,y+r),c)
                text(515,y,"?",130,ivory)
            text(515,585,"+",112,gold)
            return im
        elif shot==10:
            pass  # The overhead view is painted after the camera transforms.
        elif shot == 8:
            # Follow each pair down as it becomes one heavier cube.
            beat=min(2,int(3*t))
            q=ease((3*t-beat)*1.16)
            m=2**beat
            for side in (-1,1):
                x=360+side*(168-22*q)
                rock(x,234,m,3.22/m**(.24),.76+.13*q)
                text(x,442,m,69,ivory)
                line((x,500,360+side*50*q,500+105*q),gold,4)
            text(360,442,'+',54,gold)
            if q>0:
                rock(360,748,2*m,(.5+.5*q)*4.06/(2*m)**(.24),.76)
            if q>.7:
                text(360,960,2*m,60,gold)
        elif shot==3:

            rock(360,556,1,10.2,.72)
            for j in range(4):
                a=j*pi/2+.72
                q=ease(t*2.1-.35*j)
                if q>.41: continue
                x=360+(139+200*q)*cos(a)
                y=540+(139+200*q)*sin(a)
                poly([(x+(144+24*sin(17*k+j))*cos(k*.25),y+(130+19*sin(11*k))*sin(k*.25)) for k in range(26)],'#865640','#edbb80',3)
                for k in range(25):
                    bead_x=x+sin(k*8)*102
                    bead_y=y+cos(k)*91+q*q*174
                    line((bead_x,bead_y,bead_x+13,bead_y-5),'#eeb476',3)
            # Keep the type clear of the falling fragments.
            if t>.80:
                d.rounded_rectangle((111,617,609,710),8,"#102231","#d49b55",4)
                text(360,661,"Banded chert",54,gold)
        elif shot==4:
            left,right=story["pairs"][0]
            rock(337-72*ease(t),293,left,5.94,.69+.12*t)
            rock(378+72*ease(t),762,right,4.71,.69+.12*t)
        elif shot in (15,16,17):
            load=1-ease((t-.42)*2.2) if shot==15 else 0 if shot==16 else ease((t-.07)*2.4)
            balance(-.27*load,sale["weights"] if load>.01 else sale["weights"][:-1],1)
            if shot==16:
                text(360,135,"8 + 4 = 12",84,gold)
        elif shot==18:
            # Return along a horizontal path. The numeral travels with the stone.
            d.rounded_rectangle((48,54,319,966),115,"#081621","#d08946",9)
            d.rounded_rectangle((62,68,305,952),101,None,"#ffd488",3)
            for j,m in enumerate((1,2,4,8)):
                y=[187,379,592,812][j]
                r=60*m**(1/3)
                d.rounded_rectangle((183-r,y-r,183+r,y+r),21,"#030f17","#b1773d",4)
                if m!=2: text(183,y,m,65,"#9a8063")
            q=ease((t-.40)*2)
            x=505-322*q
            rock(x,379,2,3.04-1.39*q,.7+.41*(1-q))
            oval((x-58,321,x+58,437),ink,gold,4)
            text(x,379,2,86,ivory)
            for j,m in enumerate((8,4,1)):
                rock(511,[858,698,580][j],m,1.34,.74)
            line((352,957,667,957),gold,7)
            text(508,129,"13",133,gold)
        else:
            raise ValueError("Missing shot")
        if shot in (5,6):
            # Compose these wider angles lower in the portrait, leaving
            # negative space above the beam for narration.
            canvas=dusk().copy() if shot in (4,19) else midnight().copy()
            canvas.paste(im.crop((0,0,720,1005)),(0,0))
            im=canvas
        if (shot==7 or shot==16) and .18<t<.66:
            if shot==16: tilt=.14*sin(29*t)*math.exp(-5*(t-.18))
            # Redraw the engraved pivot at the larger focal length.
            im=midnight().copy()
            pointer=ImageDraw.Draw(im)
            for radius,col,width in [(339,"#c28043",8),(326,"#613921",4),(219,"#704928",4)]:
                pointer.ellipse((360-radius,589-radius,360+radius,589+radius),outline=col,width=width)
            pointer.text((360,115),"12 = 12" if shot==16 else "2 = 2",font=fit("12 = 12",128,600),fill=gold,anchor="mm")
            for k in range(-14,15):
                a=k*.059
                radius=282 if k%3 else 243
                pointer.line((360+radius*sin(a),589-radius*cos(a),360+306*sin(a),589-306*cos(a)),
                             fill=ivory if k else gold,width=5 if k else 11)
            pointer.line((360,566,360,914),'#ae5e36',64)
            pointer.line((360-301*cos(tilt),589-301*sin(tilt),360+301*cos(tilt),589+301*sin(tilt)),gold,48)
            pointer.polygon([(334,589),(386,589),(360+226*sin(tilt),589-226*cos(tilt))],fill=gold)
            for r,col in [(94,ink),(83,gold),(67,'#904522'),(55,ink),(23,ivory)]:
                pointer.ellipse((360-r,589-r,360+r,589+r),col)
        if shot==10 and t<.68:
            # All four weights must fit above the caption band at every frame.
            im=midnight().copy()
            d=ImageDraw.Draw(im)
            line,oval,poly=d.line,d.ellipse,d.polygon
            for j,m in enumerate((1,2,4,8)):
                y=140+j*220
                delta=ease((t-.29)*3.5)*24
                rock(293+delta,y,m,2.74/m**(.20),.54+.33*t)
                text(494+delta,y,m,71,gold)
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
         "-af","highpass=f=74,equalizer=f=255:t=q:w=1:g=-1.8,equalizer=f=3200:t=q:w=1:g=1.8,acompressor=threshold=0.14:ratio=2:attack=15:release=150,loudnorm=I=-16:TP=-1.5:LRA=9",
         "-movflags","+faststart","/tmp/final.mp4"]
    import contextlib
    previews={}
    with (subprocess.Popen(cmd,stdin=subprocess.PIPE) if selected is None else contextlib.nullcontext()) as encoder:
        for i,scene in enumerate(scenes):
            start,duration=timeline[i]
            end=timeline[i+1][0] if i+1<len(timeline) else length
            scale=stage_scale(scene) if "art" in scene else None
            words=scene["line"].split()
            chunks=[]
            stride=3 if scale else 2
            for j in range(0,len(words),stride):
                caption=" ".join(words[j:j+stride])
                chunks.append((caption,fit(caption,layout["font"] if not scale else 50 if portrait else 42,610 if portrait else 505,path if scale else "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf")))
            for frame in range(round(start*rate),round(end*rate)):
                if selected is not None and frame not in selected:
                    continue
                t=max(0,frame/rate-start)
                progress=min(1,t/(end-start))
                # Move individual layers in scene coordinates, keeping the camera fixed.
                img=(paint(scene, progress*progress*(3-2*progress), scale) if scale else weights(scene["shot"], progress))
                if not scale:
                    # One reserved caption band across every camera crop.
                    stage=midnight().copy() if story.get("palette")=="midnight" else workshop().copy()
                    stage.paste(img.crop((0,0,layout["width"],1004)),(0,0))
                    img=stage
                d=ImageDraw.Draw(img)

                idx=min(len(chunks)-1,int(t/duration*len(words))//stride)
                label,font=chunks[idx]
                caption_y=.84 if scale else layout["y"][i]/h
                if scale:
                    d.text((w//2,round(h*caption_y)),label,font=font,fill="#fff2d5",anchor="mm",stroke_width=4,stroke_fill="#121212")
                else:
                    # Split on spoken words. The highlighted word advances with the voice.
                    space=w-font.getlength(label)
                    left=round(space/2)
                    if scene["shot"] in (2,3):
                        left=56 if scene["shot"] in (2,3,10,11,13) else round(space-56)
                    active=min(len(label.split())-1,max(0,int(t/duration*len(words))-idx*stride))
                    for part,word in enumerate(label.split()):
                        width=font.getlength(word)
                        if part==active:
                            d.line((left,1113,left+width,1113),"#e2a652",5)
                            d.polygon([(left-6,1113),(left,1107),(left+6,1113),(left,1119)],fill="#ffdc97")
                        d.text((left,1056),word,font=font,fill="#ffbf60" if part==active else "#fff2d5",anchor="lm",stroke_width=3,stroke_fill="#101a24")
                        left+=font.getlength(word+" ")
                if selected is not None:
                    buf=io.BytesIO()
                    img.thumbnail((480,480),Image.Resampling.LANCZOS)
                    img.save(buf,format="JPEG",quality=90)
                    previews[frame]=buf.getvalue()
                else:
                    encoder.stdin.write(img.tobytes())
        if selected is not None:
            return previews,{}
        encoder.stdin.close()
        if encoder.wait():
            raise RuntimeError("Video encoder failed")
    return Path("/tmp/final.mp4").read_bytes(),mix


def produce(selected=None):
    story=json.loads(Path("story.json").read_text())
    layout=dict(y=[1056]*len(story["scenes"]),font=68,width=720,tray_y=812,inset=24,counter=108)
    layout.update(purchase_timing())
    layout["macro"]=[1,9,11,14,15]
    if "shot" in story["scenes"][0]:
        check_reveal(layout)
        check_layout(layout)
        check_coverage(story,layout,Path("speech.zip"))
    cfg=setup_remote()
    import modal
    image=(modal.Image.debian_slim(python_version="3.12").apt_install("ffmpeg","fonts-dejavu-core")
           .pip_install("pillow==11.3.0","numpy"))
    app=modal.App("asvs-create-video-render")
    job=app.function(image=image,serialized=True,env={"AGENT_INSTRUCTIONS":cfg["instructions"]},
                     cpu=3,memory=2048,timeout=620,max_containers=1,retries=0,scaledown_window=5)(encode)
    stamp=fingerprint("story.json")+"-"+fingerprint("speech.zip")
    with app.run():
        data,mix=job.remote(story,Path("speech.zip").read_bytes(),stamp,layout,selected)
    if selected is not None:
        return data
    if "shot" in json.loads(Path("story.json").read_text())["scenes"][0]:
        from lessons import enforce
        enforce("mix","measured" if mix.get("gap_db") else "missing")
    if mix:
        from observations import observe
        with observe("Is the music below the narration?") as row:
            row.update(**mix)
            row["evidence"]=f"Narration {mix['narration_db']} dBFS · music {mix['music_db']} dBFS · {mix['gap_db']} dB difference before mastering"
    Path("final.mp4").write_bytes(data)


if __name__ == "__main__":
    produce()
