"""Generate true full-width 64x8 Bad Apple, isotropic 80x10 -> 64x8."""
from pathlib import Path
import numpy as np
from PIL import Image
import sys, hashlib, shutil, time
src=Path(sys.argv[1]).read_bytes()
out=Path(sys.argv[2])
assert len(src)%600==0 and len(src)//600==6572
n=len(src)//600
classic=out/'classic.bin'
before=hashlib.sha256(classic.read_bytes()).hexdigest()
dest=out/'dynamic.bin'
backup=out/('dynamic.centered.'+time.strftime('%Y%m%d-%H%M%S')+'.bak')
shutil.copy2(dest,backup)
tmp=out/'dynamic.wide.tmp'
top=25.0
prev=None
positions=np.arange(51)
count=0
with tmp.open('wb') as f:
    for start in range(0,n,240):
        end=min(start+240,n)
        a=np.unpackbits(np.frombuffer(src[start*600:end*600],dtype=np.uint8)).reshape(-1,60,80)
        # Score the rows by visible edges, motion and foreground presence.
        ex=np.count_nonzero(a[:,:,1:]!=a[:,:,:-1],axis=2)
        ey=np.pad(np.count_nonzero(a[:,1:,:]!=a[:,:-1,:],axis=2),((0,0),(1,0)))
        previous=np.concatenate((a[:1] if prev is None else prev[None],a[:-1]),axis=0)
        motion=np.count_nonzero(a!=previous,axis=2)
        white=a.sum(axis=2)
        minority=np.where((white.sum(axis=1)>2400)[:,None],80-white,white)
        score=ex+ey+0.5*motion+0.12*minority
        integ=np.pad(np.cumsum(score,axis=1),((0,0),(1,0)))
        windows=integ[:,10:]-integ[:,:-10]
        for j,frame in enumerate(a):
            s=windows[j]
            cut=count==0 or motion[j].sum()>0.38*4800
            if s.max()>0:
                # Favor nearby salient content; release the prior crop on cuts.
                cost=s if cut else s-(0.008*s.max())*np.abs(positions-top)
                target=float(np.argmax(cost))
                top=target if cut else top+float(np.clip((target-top)*0.18,-0.65,0.65))
            t=int(np.clip(round(top),0,50))
            crop=frame[t:t+10,:]
            # Both axes use exactly the same scale: 64/80 == 8/10.
            image=Image.fromarray(crop*255).resize((64,8),Image.Resampling.BOX)
            packed=np.packbits(np.asarray(image)>=128,axis=1).tobytes()
            assert len(packed)==64
            f.write(packed)
            count+=1
        prev=a[-1].copy()
        if start%1200==0:print('converted',end,'/',n,flush=True)
assert count==n and tmp.stat().st_size==n*64
assert hashlib.sha256(classic.read_bytes()).hexdigest()==before
tmp.replace(dest)
print('DONE',count,'frames',dest.stat().st_size,'bytes; classic SHA256 unchanged; backup',backup,flush=True)
