"""Packed 64x8 Bad Apple animation, no second SPI owner."""
from pathlib import Path
from threading import RLock
import time
from PIL import Image
from zegar_app.core.orientation import PORTRAIT_LEFT, get_orientation
FPS=30
ASSETS=Path(__file__).resolve().parents[2]/'assets'/'bad_apple'
MODES=('dynamic','classic','portrait')
class Player:
    def __init__(self, settings=None):
        self.settings=settings
        self.lock=RLock()
        self.data=b''
        self.mode='dynamic'
        self.started=None
        self.last_index=None
        self.last_image=None
        self.last_raw=None
        self.skipped=0
        self.requests=0
    def _index(self):
        if self.started is None: return None
        i=int((time.monotonic()-self.started)*FPS)
        if i>=len(self.data)//64:
            self.stop()
            return None
        return i
    def stop(self):
        with self.lock:
            self.started=None
            self.data=b''
            self.last_image=None
            self.last_raw=None
    def _asset(self, mode):
        if mode == 'portrait' and self.settings is not None and get_orientation(self.settings) == PORTRAIT_LEFT:
            return ASSETS / 'portrait_left.bin'
        return ASSETS / (mode + '.bin')
    def start(self,mode):
        if mode not in MODES: raise ValueError('Invalid mode')
        with self.lock:
            data=self._asset(mode).read_bytes()
            if not data or len(data)%64: raise ValueError('Invalid frames')
            self.data=data
            self.mode=mode
            self.last_index=None
            self.last_image=None
            self.last_raw=None
            self.skipped=0
            self.requests=0
            self.started=time.monotonic()
    def status(self):
        with self.lock:
            i=self._index()
            return dict(playing=i is not None,mode=self.mode,elapsed=round(i/FPS,1) if i is not None else 0,duration=round(len(self.data)/64/FPS,1),available=[m for m in MODES if self._asset(m).is_file()],frames_requested=self.requests,frames_skipped=self.skipped)
    def frame(self):
        with self.lock:
            i=self._index()
            if i is None: return None
            if i!=self.last_index:
                self.skipped+=max(0,i-(self.last_index if self.last_index is not None else -1)-1)
                self.requests+=1
                self.last_index=i
                raw=self.data[i*64:(i+1)*64]
                if raw!=self.last_raw:
                    self.last_image=Image.frombytes('1',(64,8),raw)
                    self.last_raw=raw
            return self.last_image
    def frame_deadline(self):
        with self.lock:
            if self.started is None: return time.monotonic()
            return self.started+((self.last_index if self.last_index is not None else -1)+1)/FPS
def create(settings):
    return Player(settings)
