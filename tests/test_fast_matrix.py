"""Verify exact luma register equivalence, timing and transaction savings without SPI."""
import sys,time,unittest,random,tempfile
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from luma.led_matrix.device import max7219
from luma.core.render import canvas
from zegar_app.core.fast_matrix import FastMatrix
from zegar_app.extensions.modules import bad_apple
class Fake:
    def __init__(self):
        self.rows={}
        self.calls=0
    def data(self,packet):
        self.calls+=1
        if len(packet)==16 and 1<=packet[0]<=8:
            self.rows[packet[0]]=tuple(packet)
    def cleanup(self):pass
    def command(self,*args):pass
def device(angle=-90,rotate=0,reverse=False):
    serial=Fake()
    return max7219(serial,cascaded=8,block_orientation=angle,rotate=rotate,blocks_arranged_in_reverse_order=reverse),serial
class Tests(unittest.TestCase):
    def test_exact_registers(self):
        for angle in (-90,0,90,180):
            for rotate in (0,2):
                for reverse in (False,True):
                    with self.subTest(angle=angle,rotate=rotate,reverse=reverse):
                        ref,rs=device(angle,rotate,reverse)
                        fast,fs=device(angle,rotate,reverse)
                        output=FastMatrix(fast)
                        rng=random.Random(9217)
                        for raw in [bytes(64),bytes([255])*64,bytes([128])+bytes(63)]+[bytes(rng.randrange(256) for _ in range(64)) for _ in range(10)]:
                            im=Image.frombytes('1',(64,8),raw)
                            ref.display(im.copy());output.send(im)
                            self.assertEqual(fs.rows,rs.rows)
                        if angle in (-90,90):self.assertIsNotNone(output.mapping)
    def test_skip_and_reset(self):
        d,s=device(); out=FastMatrix(d); a=Image.new('1',(64,8)); b=a.copy();b.putpixel((0,0),255)
        out.send(a); calls=s.calls;out.send(a);self.assertEqual(s.calls,calls)
        out.send(b);self.assertEqual(s.calls,calls+1)
        d.display(a);out.reset();out.send(b); self.assertEqual(out.transfers,17)
    def test_deadline(self):
        p=bad_apple.Player()
        with tempfile.TemporaryDirectory() as folder, patch.object(bad_apple,'ASSETS',Path(folder)), patch.object(bad_apple.time,'monotonic',return_value=100.) as clock:
            (Path(folder)/'dynamic.bin').write_bytes(bytes(64*8))
            p.start('dynamic');self.assertIsNotNone(p.frame())
            self.assertAlmostEqual(p.frame_deadline(),100+1/30)
            self.assertIs(p.frame(),p.last_image)
            clock.return_value=100.11;p.frame()
            self.assertEqual(p.skipped,2)
            self.assertAlmostEqual(p.frame_deadline(),100+4/30)
            p.stop()
            self.assertIsNone(p.frame())
def bench():
    data=(bad_apple.ASSETS/'dynamic.bin').read_bytes()
    ims=[Image.frombytes('1',(64,8),data[i:i+64]) for i in range(0,len(data),64)]
    d,s=device(); old_calls=s.calls; t=time.monotonic()
    for im in ims:
        with canvas(d) as draw: draw.bitmap((0,0),im,fill='white')
    old_t=time.monotonic()-t;old_calls=s.calls-old_calls
    d,s=device(); t=time.monotonic(); out=FastMatrix(d); setup=time.monotonic()-t
    t=time.monotonic()
    for im in ims:out.send(im)
    new_t=time.monotonic()-t
    print('BENCH frames',len(ims),'legacy_cpu_s',round(old_t,3),'fast_cpu_s',round(new_t,3),'speedup',round(old_t/new_t,2),'setup_ms',round(setup*1000,2),'legacy_transactions',old_calls,'optimized',out.summary(),flush=True)
if __name__=='__main__':
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Tests)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():sys.exit(1)
    if (bad_apple.ASSETS/'dynamic.bin').exists():
        bench()
