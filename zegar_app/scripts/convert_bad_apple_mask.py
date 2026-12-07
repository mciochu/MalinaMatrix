"""Offline convert 80x60 packed MSB-first 30fps source to 64x8 two variants."""
from pathlib import Path
import numpy as np
from PIL import Image
import sys
src=Path(sys.argv[1]).read_bytes()
out=Path(sys.argv[2])
assert len(src)%600==0 and len(src)//600>6000
N=len(src)//600
W,H=80,60
cy,cx,h,w=30.,40.,60.,80.
prev=None
# process in batches to keep Pi memory low
def output(img,tw,th,x,y):
    canvas=Image.new('L',(64,8))
    canvas.paste(img.resize((tw,th),Image.Resampling.BOX),(x,y))
    return canvas.point(lambda p: 255 if p>=128 else 0,'1').tobytes()
with (out/'dynamic.mask.tmp').open('wb') as d,(out/'classic.mask.tmp').open('wb') as c:
    for start in range(0,N,120):
        end=min(start+120,N)
        batch=np.unpackbits(np.frombuffer(src[start*600:end*600],dtype=np.uint8)).reshape(-1,H,W)
        for a in batch:
            edge=np.zeros_like(a)
            edge[:,1:]|=a[:,1:]^a[:,:-1]
            edge[1:,:]|=a[1:,:]^a[:-1,:]
            motion=a^prev if prev is not None else np.zeros_like(a)
            weight=edge.astype(np.float32)+.65*motion
            ys=weight.sum(axis=1); xs=weight.sum(axis=0); t=float(ys.sum())
            if t>1:
                ty=float(np.dot(ys,np.arange(H))/t)
                tx=float(np.dot(xs,np.arange(W))/t)
                sy=float(np.sqrt(np.dot(ys,(np.arange(H)-ty)**2)/t))
                sx=float(np.sqrt(np.dot(xs,(np.arange(W)-tx)**2)/t))
                th=max(20,min(H,sy*2.7+10))
                tw=max(th,min(W,sx*3+12))
            else: ty,tx,th,tw=30,40,60,80
            rate=1 if prev is None or motion.mean()>.38 else .1
            cy+=(ty-cy)*rate; cx+=(tx-cx)*rate; h+=(th-h)*rate; w+=(tw-w)*rate
            ch=round(h); cw=round(w)
            top=max(0,min(H-ch,round(cy-ch/2))); left=max(0,min(W-cw,round(cx-cw/2)))
            img=Image.fromarray(a*255)
            width=min(64,max(1,round(cw*8/ch)))
            d.write(output(img.crop((left,top,left+cw,top+ch)),width,8,(64-width)//2,0))
            c.write(output(img,8,6,28,1))
            prev=a
        if start%1200==0: print('converted',end,'/',N,flush=True)
for mode in ('dynamic','classic'):
    tmp=out/(mode+'.mask.tmp')
    assert tmp.stat().st_size==N*64
    tmp.replace(out/(mode+'.bin'))
print('DONE',N,'frames',N/30,'seconds',flush=True)
