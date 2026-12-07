"""Portrait software tests (no new SPI owner)."""
import sys,unittest,tempfile
from unittest.mock import patch
from pathlib import Path
from PIL import Image,ImageDraw
from luma.core.legacy.font import TINY_FONT,LCD_FONT,proportional
from zegar_app.core import portrait
from zegar_app.core.orientation import get_orientation, LANDSCAPE, PORTRAIT_LEFT
from types import SimpleNamespace
from zegar_app import web_control
from zegar_app.extensions.modules import bad_apple
from zegar_app.config import get_settings
from zegar_app.display import _draw_weather_icon
from zegar_app.weather import weather_label
class PortraitTests(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        assets=Path(directory.name)
        right=Image.new('1',(64,8))
        right.putpixel((0,0),1)
        (assets/'portrait.bin').write_bytes(right.tobytes()*6572)
        (assets/'portrait_left.bin').write_bytes(right.transpose(Image.Transpose.ROTATE_180).tobytes()*6572)
        (assets/'dynamic.bin').write_bytes(bytes(64*6572))
        patcher=patch.object(bad_apple,'ASSETS',assets)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.base=dict(clock_text='12:34:56',night=False,mode=0,env={'temp':-12.5,'hum':100,'press':1014},font=proportional(TINY_FONT))
    def frame(self,**kwargs):
        im=portrait.render(**dict(self.base,**kwargs))
        self.assertEqual(im.size,(64,8));self.assertEqual(im.mode,'1')
        return im.transpose(Image.Transpose.ROTATE_270)
    def test_right_rotation(self):
        im=Image.new('1',(8,64))
        im.putpixel((0,0),1);im.putpixel((7,62),1)
        native=portrait.native(im)
        self.assertNotEqual(native.getpixel((0,7)),0)
        self.assertEqual(native.transpose(Image.Transpose.ROTATE_270).tobytes(),im.tobytes())
    def test_left_rotation_and_chart(self):
        image=self.frame(graph=True,hourly=[{'temp':v} for v in range(8)])
        left=portrait.render(**dict(self.base,orientation='portrait_left',graph=True,hourly=[{'temp':v} for v in range(8)]))
        self.assertEqual(left.transpose(Image.Transpose.ROTATE_90).tobytes(),image.tobytes())
        self.assertIsNone(image.crop((0,51,8,52)).getbbox())
        self.assertTrue(image.crop((0,52,8,61)).getbbox())
        raw=(bad_apple.ASSETS/'portrait.bin').read_bytes()
        left=(bad_apple.ASSETS/'portrait_left.bin').read_bytes()
        for i in range(0,len(raw),64):
            expected=Image.frombytes('1',(64,8),raw[i:i+64]).transpose(Image.Transpose.ROTATE_180).tobytes()
            self.assertEqual(left[i:i+64],expected)
    def test_day_night_sensors(self):
        for mode,key in enumerate(('temp','hum','press')):
            im=self.frame(mode=mode,graph=True,hourly=[{key:i} for i in range(18)],wifi=True)
            self.assertTrue(im.crop((0,0,8,22)).getbbox());self.assertTrue(im.crop((0,25,8,63)).getbbox());self.assertTrue(im.getpixel((7,63)))
        im=self.frame(night=True,wifi=True);self.assertEqual(im.getpixel((7,63)),0);self.assertTrue(im.getbbox())
    def test_weather(self):
        for style in ('icon','letters'):
            for kind in ('rain','snow',None):
                im=self.frame(mode=3,weather={'code':3,'temp_min':-10,'temp_max':4,'precipitation_probability':100},weather_icon=_draw_weather_icon,weather_label=weather_label,weather_style=style,preview={'enabled':True,'kind':kind,'probability':100 if kind else 0})
                self.assertTrue(im.getbbox())
    def test_messages(self):
        for effect in ('scroll_left','scroll_right','bounce','static','blink','typewriter','wave','drop'):
            self.frame(message_spec=('HELLO 123',proportional(LCD_FONT),1.2,{'effect':effect,'speed':35}))
    def test_lamp_audio_custom(self):
        self.assertIsNone(self.frame(lamp=0).getbbox());self.assertEqual(self.frame(lamp=100).getbbox(),(0,0,8,64))
        self.assertEqual(self.frame(audio=[1.0]*32).getbbox(),(0,0,8,64))
        self.assertTrue(self.frame(mode=1000,custom=[1<<63]*8).getpixel((7,63)))
    def test_animation_asset(self):
        p=bad_apple.Player();p.start('portrait')
        self.assertEqual(len(p.data),6572*64);self.assertEqual(p.frame().size,(64,8));p.stop()
        self.assertIn('portrait',bad_apple.MODES)
    def test_default_and_unsupported_geometry(self):
        default=SimpleNamespace(get=lambda section,key,fallback:fallback)
        left=SimpleNamespace(get=lambda *_:PORTRAIT_LEFT)
        self.assertEqual(get_orientation(default),LANDSCAPE)
        self.assertEqual(get_orientation(left,(32,8)),LANDSCAPE)
        self.assertEqual(get_orientation(left),PORTRAIT_LEFT)
        player=bad_apple.Player(left)
        player.start("portrait")
        self.assertEqual(player.data,(bad_apple.ASSETS/"portrait_left.bin").read_bytes())
        player.start("dynamic")
        self.assertEqual(player.data,(bad_apple.ASSETS/"dynamic.bin").read_bytes())
    def test_weather_probability_fits_with_seconds(self):
        frame=self.frame(mode=3,weather={'code':3,'temp_min':-10,'temp_max':4,'precipitation_probability':100},weather_icon=_draw_weather_icon)
        self.assertTrue(all(frame.getpixel((x,60)) for x in range(8)))
    def test_orientation_config(self):
        with patch.object(web_control,'_CONFIG_PATH',Path(__file__).resolve().parents[1]/'zegar.conf.example'):
            fields=[f for g in web_control._config_payload()['groups'] for f in g['fields']]
            f=next(f for f in fields if f['key']=='orientation' and f['section']=='display')
            self.assertTrue(f['live'])
            self.assertEqual(f['choices'],['landscape','portrait_left','portrait_right'])
            with self.assertRaises(ValueError):
                web_control._save_config_value('display','orientation','wrong')
if __name__=='__main__':unittest.main(verbosity=2)
