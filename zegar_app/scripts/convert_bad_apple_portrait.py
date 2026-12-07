"""Portrait 8x64 reframing for clockwise physical rotation, no aspect distortion."""
from pathlib import Path
import numpy as np
from PIL import Image
import sys,hashlib,json
src,out=map(Path,sys.argv[1:])
raw=src.read_bytes(); n=len(raw)//600
assert n==6572
a=np.unpackbits(np.frombuffer(raw,dtype=np.uint8)).reshape(n,60,80)
# Use already hand-reviewed vertical target as a semantic weight for horizontal tracking.
guide=np.load(out/'dynamic.manual_v2.path.npy')+5
assert len(guide)==n
pos=np.arange(74); ids=np.arange(n)
scores=np.empty((n,len(pos)),np.float32); cuts=np.zeros(n,bool)
meaningful=np.zeros(n,bool)
def win(v):
    c=np.pad(np.cumsum(v,axis=1),((0,0),(1,0)))
    return c[:,7:]-c[:,:-7]
def norm(v):return v/np.maximum(v.max(axis=1,keepdims=True),1)
for lo in range(0,n,180):
    hi=min(n,lo+180); b=a[lo:hi]
    prev=a[np.maximum(ids[lo:hi]-1,0)]
    cuts[lo:hi]=np.count_nonzero(b!=prev,axis=(1,2))>1824
    motion=(a[np.maximum(ids[lo:hi]-3,0)]!=a[np.minimum(ids[lo:hi]+3,n-1)])
    edges=np.zeros_like(b)
    edges[:,:,1:]|=b[:,:,1:]^b[:,:,:-1]
    edges[:,1:,:]|=b[:,1:,:]^b[:,:-1,:]
    total=b.sum(axis=(1,2))
    fg=np.where((total>2400)[:,None,None],1-b,b)
    pop=fg.sum(axis=(1,2))
    meaningful[lo:hi]=pop>=16
    weights=1+2.0*np.exp(-.5*((np.arange(60)[None,:]-guide[lo:hi,None])/8)**2)
    w=weights[:,:,None]
    mass=win(fg.sum(axis=1)); edge=win((edges*w).sum(axis=1)); mov=win((motion*w).sum(axis=1))
    interest=win((fg*w).sum(axis=1))
    # Prefer the center of the selected subject rather than silhouette edges.
    # Hand-reviewed Y guide tells us which part (face, hand, object) matters.
    band=np.exp(-.5*((np.arange(60)[None,:]-guide[lo:hi,None])/5.0)**2)
    band_mass=(fg*band[:,:,None]).sum(axis=1)
    centers=(band_mass*np.arange(80)).sum(axis=1)/np.maximum(band_mass.sum(axis=1),1)
    centers=np.where(band_mass.sum(axis=1)>1,centers,39.5)
    centered=np.exp(-.5*((pos[None,:]+3.5-centers[:,None])/11)**2)
    s=.18*norm(edge)+.20*norm(mov)+.32*norm(interest)+.18*norm(win(band_mass))+.12*centered
    s+=(pop<360)[:,None]*.45*norm(mass)
    s-=((pop>=16)[:,None]&(mass<4))*.95
    # The symbolic eye and yin-yang transitions have a meaningful center.
    for t0,t1 in ((140.6,141.6),(210.0,212.4)):
        mask=(ids[lo:hi]>=t0*30)&(ids[lo:hi]<=t1*30)
        s[mask]+=.65*np.exp(-.5*((pos[None,:]+3.5-39.5)/6)**2)
    scores[lo:hi]=s
cuts[0]=True
# Optimise trajectory per shot; allow movement and avoid jumping across subjects.
delta=np.abs(pos[:,None]-pos[None,:]).astype(np.float32)
pen=.022*delta+.004*delta**2; pen[delta>6]=1e6
path=np.zeros(n,np.int16); bounds=np.r_[np.flatnonzero(cuts),n]
for lo,hi in zip(bounds[:-1],bounds[1:]):
    parent=np.zeros((hi-lo,len(pos)),np.uint8); v=scores[lo].copy()
    for i in range(lo+1,hi):
        trial=v[:,None]-pen; p=trial.argmax(axis=0);parent[i-lo]=p
        v=trial[p,pos]+scores[i]; v-=v.max()
    path[hi-1]=v.argmax()
    for i in range(hi-1,lo,-1):path[i-1]=parent[i-lo,path[i]]
old={m:hashlib.sha256((out/(m+'.bin')).read_bytes()).hexdigest() for m in ('dynamic','classic')}
tmp=out/'portrait.tmp'; blank=0
with tmp.open('wb') as f:
    for i,x in enumerate(path):
        # 7.5:60 == 8:64. Rotate CCW in data, physical clockwise turn cancels it.
        left=min(72.5,max(0.,float(x)-.25))
        im=Image.fromarray(a[i]*255).resize((8,64),Image.Resampling.BOX,box=(left,0,left+7.5,60))
        logical=im.point(lambda p:255 if p>=128 else 0,'1')
        native=logical.transpose(Image.Transpose.ROTATE_90)
        data=native.tobytes(); assert len(data)==64
        blank+=int(meaningful[i] and (data==bytes(64) or data==bytes([255])*64))
        f.write(data)
        if i%1500==0:print('portrait',i,'/',n,flush=True)
assert tmp.stat().st_size==n*64
assert all(hashlib.sha256((out/(m+'.bin')).read_bytes()).hexdigest()==v for m,v in old.items())
tmp.replace(out/'portrait.bin')
np.save(out/'portrait.path.npy',path)
print(json.dumps(dict(frames=n,blank_nonblank_source=blank,dimensions='8x64',horizontal_range=[int(path.min()),int(path.max())],existing_unchanged=True)),flush=True)
