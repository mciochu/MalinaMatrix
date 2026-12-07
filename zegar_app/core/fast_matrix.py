"""Fast monochrome overlay output, preserving luma MAX7219 wiring and SPI ownership."""
from PIL import Image
import time

class FastMatrix:
    def __init__(self, device):
        self.device=device
        self.mapping=None
        self.previous=None
        self.previous_image=None
        self.frames=0
        self.transfers=0
        self.skipped=0
        self.elapsed=0.
        self.max_elapsed=0.
        try:
            self.mapping=self._build_mapping()
        except (AttributeError,ValueError,TypeError,IndexError,AssertionError):
            # Unsupported luma version or orientation: exact legacy path.
            self.mapping=None

    def _build_mapping(self):
        d=self.device
        if d.size!=(64,8) or d.mode!='1' or d.cascaded!=8:
            raise ValueError('unsupported dimensions')
        labels=Image.new('I',d.size)
        labels.putdata(range(512))
        pixels=list(d.preprocess(labels).getdata())
        if len(pixels)!=512 or set(pixels)!=set(range(512)):
            raise ValueError('invalid orientation map')
        mapping=[]
        tables={}
        for digit in range(8):
            row=[]
            for offset in d._offsets:
                coords=[(pixels[offset+digit+j*d._w],bit) for j,bit in enumerate(d._rows)]
                source={p//8 for p,_ in coords}
                if len(source)!=1 or len(coords)!=8:
                    raise ValueError('non byte-aligned mapping')
                byte=source.pop()
                key=tuple((7-p%8,bit) for p,bit in coords)
                if key not in tables:
                    tables[key]=bytes(sum(1<<bit for src,bit in key if v&(1<<src)) for v in range(256))
                row.append((byte,tables[key]))
            mapping.append(tuple(row))
        return tuple(mapping)

    def send(self,image):
        started=time.monotonic()
        raw=image.tobytes()
        self.frames+=1
        if raw==self.previous_image:
            self.skipped+=1
            return
        if self.mapping is None:
            self.device.display(image.copy())
            self.transfers+=8
        else:
            rows=tuple(bytes(table[raw[index]] for index,table in row) for row in self.mapping)
            prev=self.previous
            for i,values in enumerate(rows):
                if prev is not None and values==prev[i]:
                    continue
                register=i+self.device._const.DIGIT_0
                packet=[register,0]*8
                packet[1::2]=values
                # One transaction per digit; MAX7219 latch requires this.
                self.device.data(packet)
                self.transfers+=1
            self.previous=rows
        self.previous_image=raw
        dt=time.monotonic()-started
        self.elapsed+=dt
        self.max_elapsed=max(self.max_elapsed,dt)

    def reset(self):
        self.previous=None
        self.previous_image=None

    def summary(self):
        return {'calls':self.frames,'duplicate_frames':self.skipped,'spi_transactions':self.transfers,'send_ms_mean':round(1000*self.elapsed/max(1,self.frames-self.skipped),3),'send_ms_max':round(1000*self.max_elapsed,3),'fast_mapping':self.mapping is not None}
