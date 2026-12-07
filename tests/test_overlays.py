"""Regression tests for live overlays; no physical SPI access."""
import sys,unittest,tempfile,json,time
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from zegar_app.core.overlays import OverlayManager
from zegar_app.config import Settings
from zegar_app.core.overlays import load_fresh_module
from zegar_app import web_control
from http.server import HTTPServer
import threading,urllib.request,urllib.error

class OverlayTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.reg=Path(self.temp.name)/'overlays.json'
        self.reg.write_text(json.dumps({'bad_apple':{'label':'Bad Apple!!','modes':['dynamic','classic']}}))
        root=Path(self.temp.name)
        config=root/'test.conf'
        config.write_text('[modules]\nbad_apple = true\n')
        for mode,value in [('dynamic',0),('classic',255)]:
            (root/(mode+'.bin')).write_bytes(bytes([value])*256)
        def load(name,path,source):
            module=load_fresh_module(name,path,source)
            if name=='bad_apple':
                module.ASSETS=root
            return module
        loader=patch('zegar_app.core.overlays.load_fresh_module',side_effect=load)
        loader.start()
        self.addCleanup(loader.stop)
        self.manager=OverlayManager(Settings(str(config)),self.reg)
    def tearDown(self):
        self.manager.close()
        self.temp.cleanup()
    def test_lazy_catalog(self):
        self.assertEqual(self.manager.list()[0]['loaded'],False)
        self.assertIsNone(self.manager.frame())
    def test_modes(self):
        for mode in ('dynamic','classic'):
            self.assertTrue(self.manager.start('bad_apple',mode)['playing'])
            self.assertEqual(self.manager.frame().size,(64,8))
            self.manager.stop()
            self.assertIsNone(self.manager.frame())
    def test_reload_and_exclusive(self):
        self.manager.start('bad_apple','dynamic')
        with self.assertRaises(RuntimeError): self.manager.reload('bad_apple')
        with self.assertRaises(RuntimeError): self.manager.start('bad_apple','classic')
        self.manager.stop()
        old=self.manager._loaded['bad_apple'][2]
        self.manager.reload('bad_apple')
        self.assertIsNot(old,self.manager._loaded['bad_apple'][2])
    def test_invalid_module(self):
        with self.assertRaises(KeyError): self.manager.start('../bad_apple','dynamic')
        with self.assertRaises(ValueError): self.manager.start('bad_apple','invalid')
    def test_bad_frame(self):
        self.manager.start('bad_apple','dynamic')
        with patch.object(self.manager._active[1],'frame',return_value=Image.new('1',(1,1))):
            self.assertIsNone(self.manager.frame())
        self.assertFalse(self.manager.status('bad_apple')['playing'])
    def test_end_and_disable(self):
        self.manager.start('bad_apple','dynamic')
        self.manager._active[1].started-=300
        self.assertIsNone(self.manager.frame())
        self.manager.start('bad_apple','classic')
        with patch.object(self.manager,'enabled',return_value=False):
            self.assertIsNone(self.manager.frame())
        self.assertFalse(self.manager.status('bad_apple')['playing'])
    def test_start_after_natural_end_without_waiting_for_frame(self):
        self.manager.start('bad_apple','dynamic')
        self.manager._active[1].started-=300
        self.assertTrue(self.manager.start('bad_apple','classic')['playing'])
    def test_registry_live_and_bad_update(self):
        self.reg.write_text(json.dumps({'bad_apple':{'label':'Updated','modes':['classic']}}))
        self.assertEqual(self.manager.list()[0]['label'],'Updated')
        self.reg.write_text('{')
        self.assertEqual(self.manager.list()[0]['label'],'Updated')
    def test_failed_reload_retains_previous(self):
        self.manager.reload('bad_apple')
        old=self.manager._loaded['bad_apple'][2]
        with patch('zegar_app.core.overlays.load_fresh_module',side_effect=SyntaxError('test')):
            with self.assertRaises(SyntaxError): self.manager.reload('bad_apple')
        self.assertIs(old,self.manager._loaded['bad_apple'][2])
    def test_new_plugin_and_source_update_without_restart(self):
        directory=Path(__file__).resolve().parents[1]/'zegar_app'/'extensions'/'modules'
        with tempfile.NamedTemporaryFile(prefix='test_overlay_',suffix='.py',dir=directory,delete=False) as tmp:
            source=Path(tmp.name)
        name=source.stem
        def code(pixel):
            return """from PIL import Image
class Demo:
    playing=False
    def start(self,mode): self.playing=True
    def stop(self): self.playing=False
    def status(self): return {'playing':self.playing}
    def frame(self): return Image.new('1',(64,8),%d) if self.playing else None
def create(settings): return Demo()
""" % pixel
        try:
            source.write_text(code(0))
            self.reg.write_text(json.dumps({name:{'label':'New','modes':['demo']}}))
            self.assertEqual(self.manager.list()[0]['loaded'],False)
            self.manager.start(name,'demo')
            self.assertEqual(self.manager.frame().getpixel((0,0)),0)
            self.manager.stop()
            source.write_text(code(1))
            self.manager.start(name,'demo')
            self.assertNotEqual(self.manager.frame().getpixel((0,0)),0)
            self.manager.stop()
        finally: source.unlink(missing_ok=True)
    def test_api(self):
        with patch.object(web_control,'overlays',self.manager):
            server=HTTPServer(('127.0.0.1',0),web_control.MessageHandler)
            worker=threading.Thread(target=server.serve_forever,daemon=True); worker.start()
            base='http://127.0.0.1:%s'%server.server_port
            def req(path,data=None):
                r=urllib.request.Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json'})
                try:
                    with urllib.request.urlopen(r,timeout=5) as f:return f.status,json.load(f)
                except urllib.error.HTTPError as e:return e.code,json.load(e)
            try:
                self.assertEqual(req('/modules/overlays')[1]['modules'][0]['name'],'bad_apple')
                self.assertTrue(req('/bad-apple',{'action':'start','mode':'dynamic'})[1]['playing'])
                self.assertEqual(req('/modules/overlays/bad_apple',{'action':'reload'})[0],409)
                self.assertFalse(req('/modules/overlays/bad_apple',{'action':'stop'})[1]['playing'])
                self.assertEqual(req('/modules/overlays/bad_apple',{'action':'reload'})[0],200)
                with patch.object(web_control,'_lamp_enabled',True):
                    self.assertEqual(req('/bad-apple',{'action':'start'})[0],409)
                self.assertEqual(req('/modules/overlays/unknown')[0],404)
                self.assertEqual(req('/modules/overlays/bad_apple',{'action':'invalid'})[0],400)
            finally:server.shutdown();server.server_close()
if __name__=='__main__':unittest.main(verbosity=2)
