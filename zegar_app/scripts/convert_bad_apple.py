from pathlib import Path
import subprocess, sys
import numpy as np
from PIL import Image

# Offline converter: uniformly scale source coordinates, never stretch.
# Source is decoded at its native 4:3 aspect into a small analysis raster.
FPS=30
W,H=96,72
out=Path(sys.argv[2]); out.mkdir(parents=True,exist_ok=True)
cmd=['ffmpeg','-v','error','-threads','1','-i',sys.argv[1],'-an','-vf','fps=30,scale=96:72:force_original_aspect_ratio=decrease:flags=area,pad=96:72:(ow-iw)/2:(oh-ih)/2,setsar=1','-pix_fmt','gray','-f','rawvideo','-']
p=subprocess.Popen(cmd,stdout=subprocess.PIPE)
yy,xx=np.indices((H,W),dtype=np.float32)
prev=None; cy=H/2; crop_h=H; count=0
def encode(im):
    return np.packbits(np.asarray(im,dtype=np.uint8)>=128,axis=1).tobytes()
def place(im, width, height, x, y):
    result=Image.new('L',(64,8),0)
    result.paste(im.resize((width,height),Image.Resampling.BOX),(x,y))
    return encode(result)
with (out/'dynamic.bin.tmp').open('wb') as d,(out/'classic.bin.tmp').open('wb') as c:
    while True:
        raw=p.stdout.read(W*H)
        if not raw: break
        if len(raw)!=W*H: raise RuntimeError('partial frame')
        a=np.frombuffer(raw,dtype=np.uint8).reshape(H,W).astype(np.float32)/255
        edge=np.zeros_like(a)
        edge[:,1:]+=np.abs(a[:,1:]-a[:,:-1])
        edge[1:,:]+=np.abs(a[1:,:]-a[:-1,:])
        motion=np.abs(a-prev) if prev is not None else np.zeros_like(a)
        cut=prev is None or float(motion.mean())>0.38
        weights=edge+0.65*motion
        total=float(weights.sum())
        if total>1:
            target_y=float((weights*yy).sum()/total)
            spread=float(np.sqrt((weights*(yy-target_y)**2).sum()/total))
            target_h=float(np.clip(spread*2.7+12,24,72))
        else:
            target_y=36; target_h=72
        rate=1 if cut else .10
        cy+=(target_y-cy)*rate
        crop_h+=(target_h-crop_h)*rate
        h=int(round(crop_h)); top=int(np.clip(round(cy-h/2),0,H-h))
        im=Image.frombytes('L',(W,H),raw)
        # Entire source width retained, with a moving vertical crop.
        # Uniform scale determined by crop height; integer rounding only.
        w=min(64,max(1,round(W*8/h)))
        d.write(place(im.crop((0,top,W,top+h)),w,8,(64-w)//2,0))
        c.write(place(im,8,6,28,1))
        count+=1; prev=a
if p.wait()!=0 or count<100: raise RuntimeError('decode failed')
for mode in ('dynamic','classic'):
    tmp=out/(mode+'.bin.tmp')
    assert tmp.stat().st_size==count*64
    tmp.replace(out/(mode+'.bin'))
print('frames',count,'fps',FPS,'seconds',count/FPS,'bytes per mode',count*64,flush=True)
