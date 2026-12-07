"""Shot-aware offline reframing for Bad Apple: 80x10 -> 64x8 isotropically.

Inspired by Google AutoFlip's shot-level saliency and camera path optimization.
This is a specialized monochrome implementation, not AutoFlip or an AI detector.
"""
from pathlib import Path
import numpy as np
from PIL import Image
import sys, hashlib, shutil, time, json

W,H,CROP=80,60,10
POS=np.arange(H-CROP+1)
def windows(rows):
    x=np.pad(np.cumsum(rows,axis=1),((0,0),(1,0)))
    return x[:,CROP:]-x[:,:-CROP]
def normal(x):
    return x/np.maximum(x.max(axis=1,keepdims=True),1)
def optimize(scores,cuts):
    """Bidirectional shot-local path; full sequence optimization, no causal lag."""
    n=len(scores); path=np.empty(n,np.int16)
    delta=np.abs(POS[:,None]-POS[None,:]).astype(np.float32)
    # Allow fast movement, but prefer a coherent trajectory over jitter.
    penalty=0.024*delta+0.006*delta**2
    penalty[delta>5]=1e6
    boundaries=np.r_[np.flatnonzero(cuts),n]
    for lo,hi in zip(boundaries[:-1],boundaries[1:]):
        if hi<=lo:continue
        parent=np.zeros((hi-lo,len(POS)),np.uint8)
        v=scores[lo].copy()
        for i in range(lo+1,hi):
            trial=v[:,None]-penalty
            p=trial.argmax(axis=0)
            parent[i-lo]=p
            v=trial[p,POS]+scores[i]
            v-=v.max()
        path[hi-1]=v.argmax()
        for i in range(hi-1,lo,-1):path[i-1]=parent[i-lo,path[i]]
    return path

def main(src,out):
    raw=Path(src).read_bytes(); out=Path(out)
    assert len(raw)==6572*600
    n=len(raw)//600
    # Compact unpacked monochrome frames: ~30 MiB, conversion runs only once.
    a=np.unpackbits(np.frombuffer(raw,dtype=np.uint8)).reshape(n,H,W)
    edges=np.empty((n,H),np.float32)
    motion1=np.zeros((n,H),np.float32)
    foreground=np.empty((n,H),np.float32)
    for lo in range(0,n,240):
        hi=min(n,lo+240); b=a[lo:hi]
        edges[lo:hi]=np.count_nonzero(b[:,:,1:]!=b[:,:,:-1],axis=2)+np.pad(np.count_nonzero(b[:,1:,:]!=b[:,:-1,:],axis=2),((0,0),(1,0)))
        pr=a[np.maximum(np.arange(lo,hi)-1,0)]
        motion1[lo:hi]=np.count_nonzero(b!=pr,axis=2)
        white=b.sum(axis=2)
        foreground[lo:hi]=np.where((white.sum(axis=1)>2400)[:,None],80-white,white)
    diff=motion1.sum(axis=1)/4800
    cuts=diff>.38; cuts[0]=True
    # Isolate flash/inversion and cut boundaries from motion measurement.
    shot=np.cumsum(cuts)
    movement=np.zeros_like(motion1); denom=np.zeros(n,np.float32)
    for lag in (1,3,6):
        for direction in (-1,1):
            ids=np.arange(n); other=np.clip(ids+lag*direction,0,n-1)
            valid=(shot==shot[other])&(ids!=other)
            weight={1:.45,3:1.,6:.8}[lag]
            for lo in range(0,n,240):
                hi=min(n,lo+240)
                m=np.count_nonzero(a[lo:hi]!=a[other[lo:hi]],axis=2)
                movement[lo:hi]+=m*(weight*valid[lo:hi,None])
            denom+=weight*valid
    movement/=np.maximum(denom[:,None],1)
    # Action priority: motion dominates when enough pixels move. When still,
    # use silhouette edges and minority foreground instead of aimless panning.
    mw=windows(movement); ew=windows(edges); fw=windows(foreground)
    confidence=np.clip(movement.sum(axis=1)/100,0,1)[:,None]
    saliency=(.76*confidence)*normal(mw)+(.78-.60*confidence)*normal(ew)+(.22-.16*confidence)*normal(fw)
    # A short lookahead/lookbehind smooths ambiguous scores, never across cuts.
    score=saliency.copy(); total=np.ones((n,1),np.float32)
    ids=np.arange(n)
    for offset in (-4,-2,2,4):
        idx=np.clip(ids+offset,0,n-1)
        w=(shot==shot[idx]).astype(np.float32)[:,None]*(.35 if abs(offset)==4 else .6)
        score+=saliency[idx]*w; total+=w
    score/=total
    path=optimize(score,cuts)
    # Reproduce previous causal camera path for an objective same-input comparison.
    old_windows=windows(edges+.5*motion1+.12*foreground)
    old=np.empty(n,np.int16); top=25.
    for i,s in enumerate(old_windows):
        if s.max()>0:
            cost=s if cuts[i] else s-(.008*s.max())*np.abs(POS-top)
            target=float(np.argmax(cost))
            top=target if cuts[i] else top+float(np.clip((target-top)*.18,-.65,.65))
        old[i]=int(np.clip(round(top),0,50))
    active=(movement.sum(axis=1)>30)&(~cuts)
    def metrics(p):
        sel=mw[ids,p]
        return dict(action_capture=float(sel[active].sum()/max(1,mw.max(axis=1)[active].sum())),saliency=float(saliency[ids,p].mean()),travel=int(np.abs(np.diff(p))[~cuts[1:]].sum()),mean_step=float(np.abs(np.diff(p))[~cuts[1:]].mean()),max_step=int(np.abs(np.diff(p))[~cuts[1:]].max()))
    report={'frames':n,'shot_boundaries':int(cuts.sum()),'active_frames':int(active.sum()),'previous':metrics(old),'new':metrics(path)}
    print(json.dumps(report,indent=2),flush=True)
    # Only replace an existing asset after a measured improvement.
    assert report['new']['action_capture']>report['previous']['action_capture']
    assert report['new']['saliency']>report['previous']['saliency']
    classic=out/'classic.bin'; classic_hash=hashlib.sha256(classic.read_bytes()).hexdigest()
    dest=out/'dynamic.bin'; tmp=out/'dynamic.action.tmp'
    backup=out/('dynamic.wide.'+time.strftime('%Y%m%d-%H%M%S')+'.bak')
    shutil.copy2(dest,backup)
    with tmp.open('wb') as f:
        for i,t in enumerate(path):
            crop=a[i,int(t):int(t)+10,:]
            image=Image.fromarray(crop*255).resize((64,8),Image.Resampling.BOX)
            f.write(np.packbits(np.asarray(image)>=128,axis=1).tobytes())
            if i%1500==0:print('render',i,'/',n,flush=True)
    assert tmp.stat().st_size==n*64
    assert hashlib.sha256(classic.read_bytes()).hexdigest()==classic_hash
    np.save(out/'dynamic.action.path.npy',path)
    (out/'dynamic.action.metrics.json').write_text(json.dumps(report,indent=2))
    tmp.replace(dest)
    print('DONE, classic unchanged, backup',backup,flush=True)
if __name__=='__main__':main(*sys.argv[1:])
