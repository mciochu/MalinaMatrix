"""Hot-loadable display overlays. The clock remains the sole SPI owner."""
import hashlib
import json
import re
import sys
import threading
from pathlib import Path
from PIL import Image
from .plugin_loader import load_fresh_module

ROOT=Path(__file__).resolve().parents[1]
NAME=re.compile(r"^[a-z][a-z0-9_]{0,47}$")
class OverlayManager:
    def __init__(self, settings, registry=None):
        self.settings=settings
        self.registry=Path(registry) if registry else ROOT/'extensions'/'overlays.json'
        self._control=threading.RLock()
        self._entries={}
        self._loaded={}
        self._active=None
        self.wake=threading.Event()
    def _catalog(self):
        try:
            raw=json.loads(self.registry.read_text(encoding='utf-8'))
            if not isinstance(raw,dict) or len(raw)>32: raise ValueError('Invalid registry')
            entries={}
            for name,meta in raw.items():
                if not NAME.fullmatch(name) or not isinstance(meta,dict): raise ValueError('Invalid registry entry')
                modes=meta.get('modes')
                if not isinstance(modes,list) or not modes or len(modes)>16 or any(not isinstance(m,str) or not NAME.fullmatch(m) for m in modes): raise ValueError('Invalid modes')
                entries[name]={'label':str(meta.get('label',name))[:100],'modes':modes}
            self._entries=entries
        except (OSError,ValueError,TypeError) as exc:
            print('[OVERLAY] Registry rejected:',exc,file=sys.stderr)
        return self._entries
    def enabled(self,name):
        return self.settings.boolean('modules',name,True)
    def _meta(self,name):
        meta=self._catalog().get(name)
        if meta is None: raise KeyError('Unknown local overlay')
        return meta
    def _load(self,name,force=False):
        self._meta(name)
        path=ROOT/'extensions'/'modules'/(name+'.py')
        source=path.read_bytes()
        if len(source)>262144: raise ValueError('Module too large')
        digest=hashlib.sha256(source).hexdigest()
        old=self._loaded.get(name)
        if old and old[0]==digest and not force: return old[2]
        if self._active and self._active[0]==name: raise RuntimeError('Stop overlay before reloading')
        module=load_fresh_module(name,path,source)
        try:
            instance=module.create(self.settings)
            if not all(callable(getattr(instance,k,None)) for k in ('start','stop','status','frame')):
                raise ValueError('Overlay contract invalid')
        except Exception:
            if not old or old[1] is not module: sys.modules.pop(module.__name__,None)
            raise
        self._loaded[name]=(digest,module,instance)
        if old:
            try: old[2].stop()
            except Exception: pass
            if old[1].__name__!=module.__name__: sys.modules.pop(old[1].__name__,None)
        return instance
    def status(self,name):
        with self._control:
            meta=self._meta(name)
            item=self._loaded.get(name)
            result={'name':name,'label':meta['label'],'enabled':self.enabled(name),'playing':False,'mode':meta['modes'][0],'elapsed':0,'duration':0,'available':meta['modes'],'loaded':bool(item)}
            if item:
                try: result.update(item[2].status())
                except Exception: pass
            result['available'] = [mode for mode in meta['modes'] if mode in result['available']]
            active = self._active
            if active and active[0] == name and (not result['playing'] or not result['enabled']):
                self.stop(name)
                active = None
            result['playing'] = bool(result['playing'] and active and active[0] == name)
            return result
    def list(self):
        with self._control:
            return [self.status(n) for n in self._catalog()]
    def start(self,name,mode):
        with self._control:
            meta=self._meta(name)
            if not self.enabled(name): raise RuntimeError('Module disabled')
            if mode not in meta['modes']: raise ValueError('Invalid mode')
            if self._active and self.status(self._active[0])['playing']:
                raise RuntimeError('Stop current overlay first')
            instance=self._load(name)
            try: instance.start(mode)
            except Exception:
                try: instance.stop()
                except Exception: pass
                raise
            self._active=(name,instance)
            self.wake.set()
            return self.status(name)
    def reload(self,name):
        with self._control:
            if not self.enabled(name): raise RuntimeError('Module disabled')
            self.status(name)
            self._load(name,force=True)
            return self.status(name)
    def stop(self,name=None):
        with self._control:
            active=self._active
            if active and (name is None or name==active[0]):
                self._active=None
                try: active[1].stop()
                except Exception as exc: print('[OVERLAY] stop failed:',exc,file=sys.stderr)
                self.wake.set()
    def _retire(self,active):
        with self._control:
            if self._active is active:
                self.stop(active[0])
    def frame(self):
        active=self._active
        if not active: return None
        name,instance=active
        try:
            if not self.enabled(name): self._retire(active); return None
            frame=instance.frame()
            if frame is None: self._retire(active); return None
            if not isinstance(frame,Image.Image) or frame.mode!='1' or frame.size!=(64,8): raise ValueError('Invalid 64x8 monochrome frame')
            return frame if self._active is active else None
        except Exception as exc:
            print('[OVERLAY] frame failed:',exc,file=sys.stderr)
            self._retire(active)
            return None
    def frame_delay(self,default=0.02):
        active=self._active
        if not active: return 0.
        deadline=getattr(active[1],'frame_deadline',None)
        if callable(deadline):
            try:
                import time
                return max(0.,min(.1,float(deadline())-time.monotonic()))
            except Exception:
                pass
        return default

    def close(self):
        self.stop()
        with self._control:
            for _,module,instance in self._loaded.values():
                try: instance.stop()
                except Exception: pass
                sys.modules.pop(module.__name__,None)
            self._loaded.clear()
