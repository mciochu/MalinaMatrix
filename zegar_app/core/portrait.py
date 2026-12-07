"""Native 8x64 layouts mapped back to the single landscape SPI device."""
from PIL import Image,ImageDraw
from luma.core.legacy import text,textsize
import math
from .orientation import PORTRAIT_RIGHT, pack_portrait
DIGITS={
'0':('111','101','101','101','111'),'1':('010','110','010','010','111'),
'2':('111','001','111','100','111'),'3':('111','001','111','001','111'),
'4':('101','101','111','001','001'),'5':('111','100','111','001','111'),
'6':('111','100','111','101','111'),'7':('111','001','010','010','010'),
'8':('111','101','111','101','111'),'9':('111','101','111','001','111'),
'-':('000','000','111','000','000'),'.':('0','0','0','0','1'),
':':('0','1','0','1','0')}
def native(image, orientation=PORTRAIT_RIGHT):
    return pack_portrait(image, orientation)

def number(draw,value,y):
    value=str(value)
    widths=[len(DIGITS.get(c,DIGITS['-'])[0]) for c in value]
    width=sum(widths)+max(0,len(widths)-1)
    if width>8:raise ValueError('split number before drawing')
    x=(8-width)//2
    for ch,w in zip(value,widths):
        for dy,line in enumerate(DIGITS.get(ch,DIGITS['-'])):
            for dx,b in enumerate(line):
                if b=='1':draw.point((x+dx,y+dy),fill=1)
        x+=w+1
def glyph(draw,ch,y,font,align='center',dx=0):
    w=textsize(ch,font=font)[0]
    x=0 if align=='left' else (8-w if align=='right' else (8-w)//2)
    text(draw,(x+dx,y),ch,font=font,fill='white')
def value(draw,s,y,font,limit=64):
    s=str(s)
    groups=[]
    # Greedy packing, 2 digit characters or 1 digit with decimal punctuation.
    group=''
    for ch in s:
        candidate=group+ch
        if sum(len(DIGITS.get(c,DIGITS['-'])[0]) for c in candidate)+len(candidate)-1>8:
            groups.append(group);group=ch
        else:group=candidate
    if group:groups.append(group)
    if y+len(groups)*6-1>limit:
        return y
    for group in groups:
        number(draw,group,y);y+=6
    return y
def clock(draw,clock_text,night):
    parts=clock_text.split(':')
    if night:
        start=(64-((len(parts)-1)*10+5))//2
    else:
        start=2
    for i,part in enumerate(parts):
        y=start+10*i
        number(draw,part,y)
        if i<len(parts)-1:
            draw.line((3,y+7,4,y+7),fill=1)
    if not night:
        divider = 28 if len(parts)==3 else 20
        draw.line((2,divider,5,divider),fill=1)
    return 32

def sparkline(draw, slots, top=52, bottom=60):
    if not slots:
        return
    if len(slots)>8:
        slots=[slots[round(i*(len(slots)-1)/7)] for i in range(8)]
    values=[float(v) for v in slots if v is not None]
    if not values:
        return
    lo,hi=min(values),max(values)
    previous=None
    for x,v in enumerate(slots,8-len(slots)):
        if v is None:
            previous=None
            continue
        y=(top+bottom)//2 if hi-lo<.05 else bottom-round((float(v)-lo)/(hi-lo)*(bottom-top))
        if previous is None:
            draw.point((x,y),fill=1)
        else:
            draw.line((*previous,x,y),fill=1)
        previous=x,y

def message(draw,message,font,elapsed,options):
    effect=options.get('effect','scroll_left');speed=options.get('speed',35);align=options.get('align','center')
    step=max(6,min(9,textsize('M',font=font)[1]+1)); length=len(message)*step
    vertical=options.get('vertical','center')
    base=0 if vertical=='top' else (64-length if vertical=='bottom' else (64-length)//2)
    base=max(0,base) if length<=64 else base
    travel=abs(64-length); v=4+speed*.8
    if effect=='scroll_left':base=64-int(elapsed*v%(64+length+8))
    elif effect=='scroll_right':base=-length+int(elapsed*v%(64+length+8))
    elif effect=='bounce':
        p=elapsed*v%max(1,2*travel); base=int(min(p,2*travel-p))*(1 if length<=64 else -1)
    elif effect=='blink' and int(elapsed*(.5+speed/30)*2)%2:return
    elif effect=='typewriter':message=message[:int(elapsed*(.5+speed*.2))]
    elif effect=='drop':base=min(base,int(-length+elapsed*(2+speed*.55)))
    for i,ch in enumerate(message):
        y=base+i*step
        if -step<y<64:
            dx=round(math.sin(elapsed*(.8+speed/18)+i*.9)) if effect=='wave' else 0
            glyph(draw,ch,y,font,align,dx)
def render(*,clock_text,night,mode,env,font,weather=None,weather_icon=None,weather_label=None,weather_style='icon',preview=None,hourly=(),graph=False,wifi=False,lamp=None,message_spec=None,audio=None,custom=None,orientation=PORTRAIT_RIGHT):
    im=Image.new('1',(8,64));d=ImageDraw.Draw(im)
    if lamp is not None:
        density=max(0,min(100,lamp))
        for y in range(64):
            for x in range(8):
                if ((x*37+y*53)%100)<density:d.point((x,y),fill=1)
    elif message_spec is not None:
        message(d,*message_spec)
    elif audio is not None:
        for i,level in enumerate(audio[:32]):
            if level>=.008:
                width=max(1,min(8,round(level**.42*8)))
                d.rectangle((0,2*i,width-1,2*i+1),fill=1)
    elif custom is not None and not night:
        # Legacy screen output has eight 8x8 tiles; keep each upright in a stack.
        for y,row in enumerate(custom):
            for x in range(64):
                if row&(1<<x):d.point((x%8,(x//8)*8+y),fill=1)
    else:
        y=clock(d,clock_text,night)
        if not night:
            if mode==3 and weather is not None:
                y=32 if len(clock_text.split(":"))==3 else 24
                w=dict(weather);p=preview or {}
                if p.get('enabled') and (p.get('kind') is not None or p.get('probability')==0):
                    w.update(precipitation_kind=p.get('kind'),precipitation_probability=p.get('probability'))
                    if p.get('kind') is None:w['code']=3
                if weather_style=='icon' and weather_icon:
                    weather_icon(d,0,y,w.get('code'));y+=9
                elif weather_label:
                    for ch in str(weather_label(w.get('code')))[:(2 if y>=32 else 3)]:
                        glyph(d,ch,y,font);y+=6
                probability=w.get('precipitation_probability')
                footer=probability is not None
                for key in ('temp_min','temp_max'):
                    t=w.get(key)
                    if t is not None and y+5 <= (52 if footer else 63):
                        y=value(d,str(round(t)),y,font,limit=52 if footer else 63)
                if footer:
                    percent=max(0,min(100,round(float(probability))))
                    if percent==100:
                        # A single-stroke 1 leaves room for both zeroes.
                        d.line((0,54,0,58),fill=1)
                        for x in (2,5):
                            d.rectangle((x,54,x+2,58),outline=1)
                    else:
                        number(d,percent,54)
                    width=round(percent*8/100)
                    if width:
                        d.line((0,60,width-1,60),fill=1)
            elif mode in (0,1,2):
                key=('temp','hum','press')[mode];v=env.get(key)
                if v is not None:
                    if mode==0: s=f'{v:.1f}'
                    elif mode==1:s=f'{v:.0f}'
                    else:s=f'{v:.0f}'
                    # Use whole degrees in the compact graph view. Retain decimals otherwise.
                    if mode==0 and graph:
                        s=f'{v:.0f}'
                    reading_top=32 if len(clock_text.split(':'))==3 else 26
                    y=value(d,s,reading_top,font)
                    glyph(d,('C','%','P')[mode],y+1,font)
                if graph:
                    sparkline(d,[entry.get(key) for entry in hourly if isinstance(entry,dict)])
    if wifi and not night and lamp is None and message_spec is None and audio is None:d.point((7,63),fill=1)
    return native(im,orientation)
