"""Offline director for Malina Matrix. Run with native video, direction.json and an output directory."""
import argparse, csv, json, subprocess, tempfile
from pathlib import Path
import numpy as np
from PIL import Image
from scipy import ndimage, sparse
from scipy.interpolate import PchipInterpolator
from scipy.sparse.linalg import spsolve
N=6572
def decode(video,size,output):
    subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-i',str(video),'-map','0:v:0','-vf',f'scale={size[0]}:{size[1]}:flags=area','-fps_mode','passthrough','-pix_fmt','gray','-f','rawvideo',str(output)],check=True)
    if output.stat().st_size!=N*size[0]*size[1]:
        raise ValueError('Unexpected source dimensions or frame count')
    return np.memmap(output,mode='r',dtype='u1').reshape(N,size[1],size[0])
def curve(points,ids):
    f,x,y=np.array(points).T
    return [PchipInterpolator(f,a)(np.clip(ids,f[0],f[-1])) for a in (x,y)]
def follow(a,x,y,mode):
    # Choose only a compact component of the requested polarity near the directed subject.
    best=None
    for white in ([True,False] if mode=='flight' else [mode=='bright']):
        labels,count=ndimage.label((a>127) if white else (a<=127),np.ones((3,3)))
        sizes=np.bincount(labels.ravel())
        for j,box in enumerate(ndimage.find_objects(labels)):
            if box is None: continue
            sy,sx=box
            w=sx.stop-sx.start; h=sy.stop-sy.start; mass=sizes[j+1]
            if h>41 or w>62 or mass>940:continue
            yy,xx=np.where(labels[box]==j+1)
            cx=sx.start+xx.mean()+.5; cy=sy.start+yy.mean()+.5
            cost=((cx-x)/13)**2+((cy-y)/13)**2+0.20/max(1,mass)**.5
            if cost<2.8 and (best is None or cost<best[0]):
                # Bounding-box midpoint retains both extremes for a small shape.
                target=(sy.start+sy.stop)*.5 if h<=16 else cy
                if mode=='cup' and h>10:
                    # The rim and the hole in the handle distinguish a cup from a ball.
                    mask=labels[box]==j+1
                    holes=ndimage.binary_fill_holes(mask)&~mask
                    hy,hx=np.where(holes)
                    target=sy.start+(np.median(hy[hx>w*.55])+.5 if np.any(hx>w*.55) else .33*h)
                if mode=='apple' and h>13:
                    widths=np.bincount(yy,minlength=h)
                    slender_top=widths[:3].sum()<widths[-3:].sum()
                    target+=(-1 if slender_top else 1)*min(3,(h-10)*.22)
                weight=(1 if h<=13 else max(.15,1-(h-13)/22))*np.exp(-.32*cost)
                best=(cost,target,max(weight,.90) if mode in ('apple','cup') else weight)
    return (best[1],best[2]) if best else (y,0.)
def measure(thumbs,shots):
    tx=np.empty(N);ty=np.empty(N); z=np.empty(N); speed=np.empty(N); section=np.empty(N,int)
    grid=np.arange(60)+.5; columns=np.arange(80)+.5
    for j,s in enumerate(shots):
        start=s['points'][0][0]; end=shots[j+1]['points'][0][0] if j+1<len(shots) else N
        ids=np.arange(start,end); cx,cy=curve(s['points'],ids); tx[ids]=cx;ty[ids]=cy;section[ids]=j
        mode=s['mode']; speed[ids]={'fast':.45,'flight':.38,'edge':.7,'detail':1.2,'bright':.56,'dark':.56,'lock':1.4,'cup':.45,'apple':.5}[mode]
        for i,x,y in zip(ids,cx,cy):
            a=thumbs[i]; value=y
            if mode not in ('lock',):
                f=a.astype(float)/255
                edge=np.abs(np.diff(f,axis=1,prepend=f[:,:1]))+.9*np.abs(np.diff(f,axis=0,prepend=f[:1]))
                hweights=np.exp(-.5*((columns-x)/(9 if mode=='detail' else 12))**2)
                profile=(edge*hweights).sum(1)
                # Center the local shape detail; retain the editor's priority in clutter.
                radius=4.8 if mode=='detail' else 6
                w=profile*np.exp(-.5*((grid-y)/radius)**2)
                if w.sum()>.08:
                    value=.35*y+.65*float(w@grid/w.sum())
                if mode in ('bright','dark','flight','cup','apple'):
                    target,alpha=follow(a,x,y,mode)
                    value=(1-alpha)*value+alpha*target
            z[i]=np.clip(value,5,55)
    return tx,ty,z,speed,section
def smooth(z,speed,thumbs):
    # Offline two-sided trend filtering: promote holds and straight pans, limiting acceleration.
    delta=np.zeros(N); delta[1:]=np.mean(np.abs(np.diff(thumbs.astype(np.int16),axis=0)),axis=(1,2))/255
    # True reversals/flashes and two subject hand-offs across opposite screen edges.
    cuts=set(np.where(delta>.52)[0])|{365,4799}
    paths=[]
    for lo,hi in zip(sorted({0,*cuts}),sorted({*cuts,N})):
        if lo==hi: continue
        y=z[lo:hi];n=len(y)
        if n<4:paths.extend(y);continue
        d=sparse.diags([-1.,1.],[0,1],shape=(n-1,n),format='csc')
        d2=sparse.diags([1.,-2.,1.],[0,1,2],shape=(n-2,n),format='csc')
        factor=speed[lo:hi]
        rate=np.abs(ndimage.gaussian_filter1d(y,2,order=1,mode='nearest'))
        bend=12*factor[1:-1]**2/(1+.5*rate[1:-1])
        sol=y.copy(); eye=sparse.eye(n,format='csc')
        for _ in range(10):
            vel=1.8*factor[:-1]/np.sqrt(np.diff(sol)**2+.035**2)
            accel=bend/np.sqrt(np.diff(sol,n=2)**2+.075**2)
            sol=spsolve(eye+d.T@sparse.diags(vel)@d+d2.T@sparse.diags(accel)@d2,y)
        paths.extend(sol)
    return np.clip(paths,5,55),cuts
def encode(rows,path,shots,section,focus_x,focus_y):
    packed=np.zeros((N,8,8),np.uint8)
    for i,center in enumerate(path):
        # Pixel-area integrals at subpixel row boundaries. 480/64 = 360/(48) = 7.5.
        boundaries=np.clip((center-5)*6+np.arange(9)*7.5,0,360)
        indices=np.floor(boundaries).astype(int); frac=boundaries-indices
        image=rows[i];cs=np.vstack((np.zeros((1,64),np.int32),image.cumsum(axis=0,dtype=np.int32)))
        integ=cs[indices]+frac[:,None]*image[np.minimum(indices,359)]
        gray=np.diff(integ,axis=0)/7.5
        lit=gray>=127.5
        # A subpixel speck crossing an LED boundary may have no majority pixel.
        # Recover an actual source extremum only if the entire crop is single-colour.
        if not lit.any() and gray.max()>=35:lit[np.unravel_index(gray.argmax(),gray.shape)]=True
        elif lit.all() and gray.min()<=220:lit[np.unravel_index(gray.argmin(),gray.shape)]=False
        mode=shots[section[i]]['mode']
        if mode in ('bright','dark','apple','cup'):
            white=mode=='bright'
            intensity=gray if white else 255-gray
            # Preserve a distinct subpixel component at the directed subject only.
            # Area coverage stays the default wherever a component already lights an LED.
            rr,cc=np.indices(lit.shape)
            near=(abs(cc+.5-focus_x[i]*.8)<2.5)&(abs(rr+.5-(focus_y[i]-center+5)*.8)<2.5)
            if np.any(near) and not np.any(near&(lit==white)):
                labels,_=ndimage.label(intensity>=32,np.ones((3,3)))
                for label in np.unique(labels[near]):
                    if label==0:continue
                    component=labels==label
                    if component.sum()>8 or np.any(component&(lit==white)):continue
                    value=np.where(component&near,intensity,0)
                    if value.max()>=52 and intensity[component].sum()>=115:
                        lit[np.unravel_index(value.argmax(),value.shape)]=white
        packed[i]=np.packbits(lit,axis=1)
    return packed
def main():
    parser=argparse.ArgumentParser()
    for item in ('video','directions','out'):parser.add_argument(item,type=Path)
    p=parser.parse_args();shots=json.loads(p.directions.read_text())
    p.out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        rows=decode(p.video,(64,360),Path(tmp)/'rows')
        thumbs=decode(p.video,(80,60),Path(tmp)/'thumbs')
        x,y,z,speed,section=measure(thumbs,shots)
        path,cuts=smooth(z,speed,thumbs)
        packed=encode(rows,path,shots,section,x,z);packed.tofile(p.out/'dynamic.bin')
        with (p.out/'camera.csv').open('w',newline='') as fp:
            wr=csv.writer(fp);wr.writerow(['frame','section','focus_x_80','guide_y_60','measured_y_60','crop_top_360','edit_reset'])
            wr.writerows((i,section[i]+1,round(x[i],2),round(y[i],2),round(z[i],2),round((path[i]-5)*6,4),int(i in cuts)) for i in range(N))
if __name__=='__main__':main()
