"""Manual storyboard-guided reframing; exact 8:1 crop, no stretching."""
from pathlib import Path
import numpy as np
from PIL import Image
import sys, hashlib, shutil, time, json
from convert_bad_apple_action import optimize, windows, normal, POS
src=Path(sys.argv[1]); out=Path(sys.argv[2])
raw=src.read_bytes(); n=len(raw)//600
assert n==6572
a=np.unpackbits(np.frombuffer(raw,dtype=np.uint8)).reshape(n,60,80)
anchors=json.loads((out/'manual_priorities.json').read_text())['anchors']
times=np.array([i['t']*30 for i in anchors]); tops=np.array([i['top'] for i in anchors])
ids=np.arange(n)
target=np.interp(ids,times,tops)
old=np.load(out/'dynamic.action.path.npy')
assert len(old)==n
scores=np.empty((n,51),np.float32); cuts=np.zeros(n,bool); cuts[0]=True
for lo in range(0,n,240):
    hi=min(n,lo+240); b=a[lo:hi]
    prev=a[np.maximum(ids[lo:hi]-1,0)]
    diff=np.count_nonzero(b!=prev,axis=2)
    cuts[lo:hi]=diff.sum(axis=1)>1824
    edges=np.count_nonzero(b[:,:,1:]!=b[:,:,:-1],axis=2)+np.pad(np.count_nonzero(b[:,1:,:]!=b[:,:-1,:],axis=2),((0,0),(1,0)))
    # Manual point of interest takes precedence. Actual local edge detail
    # and nearby motion refine framing between storyboard samples.
    motion=np.count_nonzero(a[np.maximum(ids[lo:hi]-3,0)]!=a[np.minimum(ids[lo:hi]+3,n-1)],axis=2)
    scene=normal(windows(edges+.7*motion))
    guide=np.exp(-.5*((POS[None,:]-target[lo:hi,None])/5.0)**2)
    auto=np.exp(-.5*((POS[None,:]-old[lo:hi,None])/9.0)**2)
    scores[lo:hi]=.72*guide+.23*scene+.05*auto
cuts[0]=True
path=optimize(scores,cuts)
assert path.min()>=0 and path.max()<=50
sample=np.minimum(n-1,np.round(times).astype(int))
report={'anchors':len(anchors),'frames':n,'old_anchor_error':float(np.abs(old[sample]-tops).mean()),'new_anchor_error':float(np.abs(path[sample]-tops).mean()),'old_within_5':float((np.abs(old[sample]-tops)<=5).mean()),'new_within_5':float((np.abs(path[sample]-tops)<=5).mean())}
print(json.dumps(report),flush=True)
assert report['new_anchor_error']<report['old_anchor_error']
classic=out/'classic.bin'; digest=hashlib.sha256(classic.read_bytes()).hexdigest()
dest=out/'dynamic.bin'; tmp=out/'dynamic.manual.tmp'
backup=out/('dynamic.action.'+time.strftime('%Y%m%d-%H%M%S')+'.bak')
shutil.copy2(dest,backup)
with tmp.open('wb') as f:
    for i,t in enumerate(path):
        image=Image.fromarray(a[i,int(t):int(t)+10,:]*255).resize((64,8),Image.Resampling.BOX)
        f.write(np.packbits(np.asarray(image)>=128,axis=1).tobytes())
        if i%1500==0:print('render',i,'/',n,flush=True)
assert tmp.stat().st_size==n*64
assert hashlib.sha256(classic.read_bytes()).hexdigest()==digest
np.save(out/'dynamic.manual.path.npy',path)
(out/'dynamic.manual.metrics.json').write_text(json.dumps(report,indent=2))
tmp.replace(dest)
print('DONE; classic unchanged; backup',backup,flush=True)
