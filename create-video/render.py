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

    if "shot" in scenes[0]:
        # Original resonances at the bead release and pan impacts.
        import array
        with wave.open("/tmp/narration.wav","rb") as wf:
            samples=array.array("h",wf.readframes(wf.getnframes()))
        for shot,phase,pitch in [(0,.18,1350),(1,.83,1050),(5,.18,213),(6,.56,506),
                                 (8,.18,335),(8,.51,391),(8,.84,447),(11,.1,187),
                                 (13,.4,392),(13,.73,659),(14,.86,528),(19,.18,1350)]:
            start=timeline[shot][0]
            end=timeline[shot+1][0] if shot+1<len(timeline) else length
            pos=round((start+phase*(end-start))*24000)
            for k in range(min(18000,len(samples)-pos)):
                u=k/24000
                hit=sum(math.sin(2*math.pi*pitch*h*u)/h for h in (1,2.71,4.2))
                samples[pos+k]=max(-32000,min(32000,samples[pos+k]+int(1450*hit*math.exp(-9*u))))
        with wave.open("/tmp/narration.wav","wb") as wf:
            wf.setparams((1,2,24000,0,"NONE",""))
            wf.writeframes(samples.tobytes())
    path="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    def fit(text,size,width):
        while size>15:
            font=ImageFont.truetype(path,size)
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

    def weights(shot, t):
        """Engraved stone, copper and carnelian on an indigo ground."""
        from math import sin, cos, pi, sqrt
        import random
        rng = random.Random(18)
        ink, gold, ivory = '#091924', '#ffba59', '#fff1cb'
        im=workshop().copy()
        if story.get('palette')=='midnight':
            r,g,b=im.split()
            im=Image.merge("RGB",(b,g,r))
        d=ImageDraw.Draw(im)
        line, oval, poly = d.line, d.ellipse, d.polygon
        for j in range(152):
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
            line((360,270,360,900),'#854323',25)
            line((355,270,355,900),gold,5)
            poly([(260,918),(460,918),(380,840),(340,840)],'#ba642c')
            line((247,918,474,918),gold,8)
            for side in (-1,1):
                x,y=cx+side*195*cos(tilt),cy+side*195*sin(tilt)
                line((cx,cy,x,y),'#ab5326',22)
                line((cx,cy-8,x,y-8),gold,5)
                oval((x-15,y-15,x+15,y+15),gold,ink,3)
                base=y+327
                for dx in (-144,0,144):
                    line((x,y,x+dx,base),'#efb765',4)
                oval((x-145,base-23,x+145,base+23),'#74301f',gold,4)
                if 10<=shot<=14 and side<0:
                    for j,(m,u) in enumerate(zip([8,4,1],drops)):
                        if u>0:
                            y1=base-[76,192,276][j]
                            x1=94+(x-94)*u-27*sin(u*pi)
                            y0=[75,169,306][j]
                            rock(x1,y0+(y1-y0)*u,m,.64+.68*u,.66+.1*u)
                elif shot==9:
                    if side<0:
                        rock(x,base-103,8,1.7,.72)
                    else:
                        for k in range(8):
                            q=ease(11*t-k)
                            if q>0:
                                rock(x-99+66*(k%4),base-31-56*(k//4)-226*(1-q),1,.91,.72)
                elif pair:
                    if side < 0:
                        rock(x,base-107-(160*(1-ease(3*t)) if shot==5 else 0),pair*2,1.7)
                    else:
                        rock(x-71,base-63-(160*(1-ease(3*t)) if shot==5 else 0),pair,1.27)
                        if shot!=5:
                            rock(x+71,base-63-191*(1-fill),pair,1.27)
                elif side<0 and shot in (0,1,19):
                    for j,m in enumerate(masses):
                        fall=65*(1-ease((t-[0,.28,.62][j])*6)) if shot==13 else 0
                        rock(x,base-[76,192,276][j]-fall,m,1.32,.76)
                elif side<0:
                    for j,m in enumerate(masses):
                        z=[-77,24,101,61][j]
                        fall = 530*ease(1.6*t) if shot==15 and j==0 else 0
                        if shot in (16,17,18):
                            fall = 194*(1-ease((load-j*.16)*3.1))
                        rock(x+z,base-[55,45,30,117][j]-fall,m,.94)
                else:
                    count = sum(masses) if shot in (16,17,18) else 15 if shot==15 else 9 if shot in (0,1,14,19) else 10
                    for j in range(count):
                        row=0 if j<5 else 1 if j<9 else 2 if j<12 else 3 if j<14 else 4
                        k=j-[0,5,9,12,14][row]
                        drop=224*(1-ease((fill*(count+5)-j)/5))
                        if drop<222:
                            bead(x+(k-(4-row)/2)*53,base-23-row*46-drop,28,j==9 if shot==14 else None)
                d.pieslice((x-148,base-70,x+148,base+70),0,180,'#ce692a')
                for k in range(-147,148):
                    z=math.sqrt(1-(k/148)**2)
                    f=.22+.52*z+.6*math.exp(-((k+52)/32)**2)+.33*math.exp(-((k-95)/13)**2)
                    line((x+k,base,x+k,base+68*z),(min(255,int(214*f)),int(122*f),int(48*f)),1)
                for j in range(5):
                    d.arc((x-147,base-70+j*6,x+147,base+70-j*6),8,172,gold,2)
                line((x-148,base,x+148,base),'#ffdd88',7)
                if shot in (6,7,8,9,16,17,18):
                    if pair:
                        value=pair*2 if side<0 or fill>.85 else pair
                    elif shot==9:
                        value=8 if side<0 else min(8,int(t*11))
                    else:
                        value=sum(masses) if side<0 or shot!=13 else None
                    if value:
                        text(x,base+102,value,53,gold)
            for r,c in [(32,ink),(26,gold),(17,'#873e1d'),(7,ivory)]:
                oval((360-r,410-r,360+r,410+r),c)

        phase = 0.0
        load = min(1, t*2)
        if shot in (0,1,19):
            # One bead comes off the top of the pile. Its flight and the
            # damped response of the beam share the same release instant.
            u=1-ease(t*1.38) if shot==19 else .89+.11*t if shot==1 else .18+.82*t
            v=ease((u-.13)/.72)
            tilt=-story.get("swing",.32)*ease((u-.17)/.23)
            tilt+=.082*sin(29*u)*math.exp(-2*u)
            balance(tilt,[8,4,1],1)
            bx=360+195*cos(tilt)
            by=410+195*sin(tilt)+327-116
            x=bx-27-170*v+85*sin(v*pi)
            y=by-230*sin(pi*v)+56*v
            r=29+218*v**3+(165*t if shot==1 else 0)
            if v>.4:
                im=im.filter(ImageFilter.GaussianBlur(9*ease((v-.4)*2)))
            piece=gem(True).rotate(-310*v,resample=Image.Resampling.BILINEAR)
            piece=piece.resize((round(2*r),round(2*r)),Image.Resampling.LANCZOS)
            im.paste(piece,(round(x-r),round(y-r)),piece)
            if shot==0 and t<.31:
                q=ease(t/.31)
                # Start in the pan. Reveal the fulcrum as the load changes.
                rw=242+478*q
                rh=rw*1280/720
                a=(538-121)*(1-q)
                b=(591-215)*(1-q)
                im=im.resize((720,1280),Image.Resampling.BICUBIC,box=(a,b,min(720,a+rw),min(1280,b+rh)))
            return im
        elif shot==2:
            # Pull through the bore to the stones below.
            text(360,133,"Indus Valley",67,gold)
            if shot==2:
                # Reconstructed stamp seal with a long-horned humped bull.
                clay, relief = '#d7b587', '#513322'
                d.rounded_rectangle((88,205,494,601),31,clay,relief,8)
                d.rounded_rectangle((105,221,476,584),19,None,relief,3)
                line((126,261,451,261),relief,3)
                poly([(169,395),(216,367),(257,316),(291,331),(310,374),(419,361),
                      (445,387),(424,458),(436,542),(402,542),(389,455),(288,464),
                      (270,546),(245,546),(238,456),(201,425),(153,450),(134,427)],relief)
                for k in range(8):
                    d.arc((211+k*4,351,307+k*4,456),74,148,clay,2)
                line((439,390,456,450,447,514),relief,6)
                poly([(172,404),(126,364),(125,310),(146,354),(203,390)],relief)
                poly([(190,394),(212,336),(200,310),(189,354),(157,392)],relief)
                oval((164,401,173,410),clay)
                line((127,549,453,549),relief,4)
                rock(469,704,1,4.6,.31+.66*t)
                for j in range(8):
                    bead(85+j*32,740+91*sin(j/3+t),24)
            size=round(512+850*ease(3*t))
            if t<.39:
                lens=gem(True).resize((size,size))
                lens.putalpha(lens.getchannel("A").point(lambda a: int(a*(1-ease(t*3)))))
                im.paste(lens,(360-size//2,560-size//2),lens)
        elif shot in (5,6,7):
            phase=0 if shot==5 else ease((t-.08)*1.9) if shot==6 else 1-.65*sin(t*pi)**4
            tilt=-.39*(1-phase)+.046*sin(24*t)*(1-t)
            balance(tilt,[],phase,1)

        elif 10<=shot<=14:
            # One weighing, continuous across five lines. The front edge
            # of the same workbench holds the stones still available.
            beat=shot-10+t
            drops=[ease((beat-start)/.35) for start in (1.04,3.08,3.52)]
            poured=ease((beat-4.02)*1.38)
            total=sum(m for m,u in zip([8,4,1],drops) if u>=.96)
            tilt=-.19*drops[0]-.105*drops[1]-.035*drops[2]+.15*poured
            balance(tilt,[],poured)
            label='0' if total==0 else '8' if total==8 else '8 + 4 = 12' if total==12 else '8 + 4 + 1'
            if beat>=4.72: label='13 > 12'
            text(438,106,'13 units',50,ivory)
            d.text((438,203),label,anchor='mm',font=fit(label,99,436),fill=gold)
            for j,(m,u) in enumerate(zip([8,4,2,1],[drops[0],drops[1],0,drops[2]])):
                y=[75,169,243,306][j]
                if not u:
                    lit=shot==12 and m in (1,4)
                    rock(94+12*lit*sin(t*pi),y,m,.74,.66)
                    text(174,y,m,50,gold if lit else ivory)
        elif shot == 8:
            unit = 2**min(2,int(t*3))
            phase = ease((t*3 % 1)*1.45)
            text(360,166,f'{unit*2} = {unit} + {unit}',91,gold)
            balance(-.31*(1-phase),[],phase,unit)
        elif shot==3:
            text(360,139,"Banded chert",61,gold)
            rock(360,554,1,5.9,.72)
            for j in range(4):
                a=j*pi/2+.72
                q=ease(t*2.1-.35*j)
                x=360+(139+506*q)*cos(a)
                y=540+(139+506*q)*sin(a)
                poly([(x+(144+24*sin(17*k+j))*cos(k*.25),y+(130+19*sin(11*k))*sin(k*.25)) for k in range(26)],'#865640','#edbb80',3)
                for k in range(25):
                    bead_x=x+sin(k*8)*102
                    bead_y=y+cos(k)*91+q*q*174
                    line((bead_x,bead_y,bead_x+13,bead_y-5),'#eeb476',3)
        elif shot==4:
            y=550+300*ease((t-.74)*4)
            rock(181,y,1,3.05,.63)
            rock(916-471*ease(t*2.2),y-76,8,2.53,.05+1.32*t)
        elif shot==9:

            balance(-.3*(1-ease(t*1.24)),[],t)
        elif shot==15:
            balance(-.21+.49*ease(t*2),[8,4,2,1],1)
        elif shot in (16,17,18):
            first, count = (1,7) if shot == 16 else (8,8) if shot==17 else (15,1)
            u = min(count-.001,(t*.72+.28*t*t)*count if shot==16 else t*count)
            n = first+int(u)
            load = u-int(u) if shot!=18 else 1
            masses = [m for m in (8,4,2,1) if m&n]
            text(360,162,' + '.join(map(str,masses))+' = '+str(n) if len(masses)>1 else str(n),63,gold)
            balance(.19*(1-ease(load*1.55)) if shot!=18 else .03*sin(t*8)*(1-t),masses,1)
        else:
            raise ValueError("Missing shot")
        if shot==7 and .18<t<.78:
            # Cut to a macro view of the pivot during the deflection.
            im=im.resize((720,1280),Image.Resampling.BICUBIC,box=(276,288,444,586))
            pointer=ImageDraw.Draw(im)
            for k in range(-8,9):
                a=k*.095
                pointer.line((360+280*sin(a),523-280*cos(a),360+306*sin(a),523-306*cos(a)),
                             fill=ivory if k else gold,width=5 if k else 11)
            pointer.polygon([(341,480),(379,480),(360+261*sin(tilt),523-261*cos(tilt))],fill=gold)
        if shot in (10,11,12,13,14):
            # Move through the same set without resetting a single weight.
            # The opening insert shows the stone inventory at reading size.
            if shot==10 and t<.82:
                k=ease(max(0,t-.48)/.34)
                box=(6*(1-k),0,218+502*k,377+903*k)
                im=im.resize((720,1280),Image.Resampling.BICUBIC,box=box)
            if shot in (11,13,14):
                f={11:.42,13:.53,14:.55}[shot]
                q=ease(1-abs(t-f)/.38)
                if q>0:
                    z=1+q*1.47
                    cx=543 if shot==14 else 172
                    cy=652 if shot==11 else 617
                    rw,rh=720/z,1280/z
                    x0=max(0,min(720-rw,cx-rw/2))
                    y0=max(0,min(1280-rh,cy-rh*.44))
                    im=im.resize((720,1280),Image.Resampling.BICUBIC,box=(x0,y0,min(720,x0+rw),min(1280,y0+rh)))
        if shot==5 and t<.67:
            factor=1+1.52*(1-ease(t/.67))
            rw,rh=720/factor,1280/factor
            x0=max(0,min(720-rw,181-rw/2))
            y0=max(0,min(1280-rh,653-rh*.46))
            im=im.resize((720,1280),Image.Resampling.BICUBIC,box=(x0,y0,min(720,x0+rw),min(1280,y0+rh)))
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
