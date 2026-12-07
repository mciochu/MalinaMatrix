"""Second visual edit: denser hand-selected guides and subject retention."""
from pathlib import Path
import numpy as np
from PIL import Image
import sys, hashlib, shutil, time, json
from convert_bad_apple_action import optimize, windows, normal, POS
src,out=map(Path,sys.argv[1:])
raw=src.read_bytes(); n=len(raw)//600
assert n==6572
a=np.unpackbits(np.frombuffer(raw,dtype=np.uint8)).reshape(n,60,80)
anchors=json.loads((out/'manual_priorities_v2.json').read_text())['anchors']
anchors=[k for k in anchors if round(k['t']*30)<n]
times=np.array([k['t']*30 for k in anchors]); tops=np.array([k['top'] for k in anchors])
ids=np.arange(n); target=np.interp(ids,times,tops)
old=np.load(out/'dynamic.manual.path.npy')
old_data=(out/'dynamic.bin').read_bytes()
scores=np.empty((n,51),np.float32); cuts=np.zeros(n,bool)
meaningful=np.zeros(n,bool); retention=np.empty((n,51),np.float32)
for lo in range(0,n,240):
    hi=min(n,lo+240); b=a[lo:hi]
    prev=a[np.maximum(ids[lo:hi]-1,0)]
    diff=np.count_nonzero(b!=prev,axis=2)
    cuts[lo:hi]=diff.sum(axis=1)>1824
    edges=np.count_nonzero(b[:,:,1:]!=b[:,:,:-1],axis=2)+np.pad(np.count_nonzero(b[:,1:,:]!=b[:,:-1,:],axis=2),((0,0),(1,0)))
    motion=np.count_nonzero(a[np.maximum(ids[lo:hi]-3,0)]!=a[np.minimum(ids[lo:hi]+3,n-1)],axis=2)
    white=b.sum(axis=2); total=white.sum(axis=1)
    minority=np.where((total>2400)[:,None],80-white,white)
    population=minority.sum(axis=1)
    meaningful[lo:hi]=population>=16
    mass=windows(minority); retention[lo:hi]=mass
    scene=normal(windows(edges+.7*motion))
    guide=np.exp(-.5*((POS[None,:]-target[lo:hi,None])/4.5)**2)
    # Especially protect small isolated shapes and avoid entirely blank crops.
    small=(population<360)&(population>=16)
    object_score=normal(mass)
    s=.74*guide+.20*scene+.06*object_score
    s+=small[:,None]*(.42*object_score)
    s-=((population>=16)[:,None] & (mass<4))*.95
    scores[lo:hi]=s
cuts[0]=True
path=optimize(scores,cuts)
assert path.min()>=0 and path.max()<=50
sample=np.round(times).astype(int)
def blank(data):
    q=np.frombuffer(data,dtype=np.uint8).reshape(n,64)
    return ((q==0).all(axis=1)|(q==255).all(axis=1))&meaningful
def render(frame,t):
    image=Image.fromarray(frame[int(t):int(t)+10,:]*255).resize((64,8),Image.Resampling.BOX)
    return np.packbits(np.asarray(image)>=128,axis=1).tobytes()
classic=out/'classic.bin'; digest=hashlib.sha256(classic.read_bytes()).hexdigest()
dest=out/'dynamic.bin'; tmp=out/'dynamic.manual_v2.tmp'
with tmp.open('wb') as f:
    for i,t in enumerate(path):
        f.write(render(a[i],t))
        if i%1500==0:print('render',i,'/',n,flush=True)
new_data=tmp.read_bytes()
report={'anchors':len(anchors),'frames':n,'old_anchor_error':float(np.abs(old[sample]-tops).mean()),'new_anchor_error':float(np.abs(path[sample]-tops).mean()),'old_blank_on_nonblank_source':int(blank(old_data).sum()),'new_blank_on_nonblank_source':int(blank(new_data).sum()),'old_empty_crop_source':int(((retention[ids,old]<4)&meaningful).sum()),'new_empty_crop_source':int(((retention[ids,path]<4)&meaningful).sum())}
print(json.dumps(report,indent=2),flush=True)
assert len(new_data)==n*64 and report['new_anchor_error']<report['old_anchor_error']
assert report['new_blank_on_nonblank_source']<=report['old_blank_on_nonblank_source']
assert hashlib.sha256(classic.read_bytes()).hexdigest()==digest
backup=out/('dynamic.manual_v1.'+time.strftime('%Y%m%d-%H%M%S')+'.bak')
shutil.copy2(dest,backup)
np.save(out/'dynamic.manual_v2.path.npy',path)
(out/'dynamic.manual_v2.metrics.json').write_text(json.dumps(report,indent=2))
tmp.replace(dest)
print('DONE; classic unchanged; backup',backup,flush=True)
