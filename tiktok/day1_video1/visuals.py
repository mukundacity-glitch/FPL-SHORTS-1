"""Original reusable broadcast background and portrait scene artwork."""
import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageOps

PALETTES = [('#58e6ff', '#4057ff'), ('#c4ff63', '#156d73'), ('#ffbf69', '#852c63'), ('#bda0ff', '#284e96')]


def create_background(path):
    width, height = 1080, 1920
    im = Image.new('RGB', (width, height))
    pixels = im.load()
    for y in range(height):
        for x in range(width):
            a = math.exp(-(((x-1060)/640)**2 + ((y-500)/850)**2))
            b = math.exp(-(((x+80)/650)**2 + ((y-1550)/650)**2))
            pixels[x,y] = (int(4+13*b+3*a), int(10+22*a+7*b), int(23+39*a+24*b))
    glow = Image.new('RGBA', im.size)
    g = ImageDraw.Draw(glow)
    for i in range(6):
        y = 1250+i*93
        g.arc((-480, y-740, 1570, y+200), 10, 170, fill=(60,140,255,120), width=3)
    g.line([(0,1710),(540,1260),(1080,1710)], fill=(80,220,255,140), width=4)
    im = Image.alpha_composite(im.convert('RGBA'), glow.filter(ImageFilter.GaussianBlur(20)))
    d = ImageDraw.Draw(im)
    for x in range(-500,1700,120):
        d.line((x,1920,540+(x-540)*.24,1280),fill=(82,148,190,22),width=1)
    for y in (1330,1390,1480,1610,1790):
        d.line((0,y,1080,y),fill=(82,148,190,20),width=1)
    for x in range(28,1080,36):
        for y in range(210,1750,36):
            if x>880 or x<45:
                d.ellipse((x,y,x+2,y+2),fill=(110,176,224,38))
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    im.convert('RGB').save(path)


def premium_frame(a,s,i,media,base,original,caption):
    from render import text, wrap, paste, W, H, WHITE, MUTED, GOLD
    im=base.copy().convert('RGBA')
    accent, secondary=PALETTES[a['gameweek']%len(PALETTES)]
    layer=Image.new('RGBA',im.size)
    d=ImageDraw.Draw(layer)
    d.rounded_rectangle((55,205,916,1390),radius=32,fill=(5,13,28,224),outline=accent,width=2)
    d.rounded_rectangle((73,226,268,267),radius=12,fill=accent)
    text(d,(170,232),'DAY 1 / VIDEO 1',21,'#071020',180,'mt')
    text(d,(884,235),f"GW{a['gameweek']} REVIEW",23,MUTED,560,'rt')
    titlelines=wrap(d,s['title'],745,55)
    for k,line in enumerate(titlelines):text(d,(90,300+k*62),line,55,WHITE,745)
    for k in range(8):
        d.rounded_rectangle((90+k*98,440,171+k*98,446),radius=3,fill=accent if k<=i else '#26374c')
    im=Image.alpha_composite(im,layer)
    cards=s['cards']; single=len(cards)==1
    for j,c in enumerate(cards):
        y=482 if single else 485+j*411
        h=865 if single else 387
        layer=Image.new('RGBA',im.size);d=ImageDraw.Draw(layer)
        d.rounded_rectangle((80,y,891,y+h),radius=24,fill=(16,31,53,247),outline='#304963',width=2)
        d.rounded_rectangle((82,y+22,87,y+h-22),radius=2,fill=accent)
        if single:
            d.ellipse((160,y+70,740,y+650),fill=(35,71,108,100))
        im=Image.alpha_composite(im,layer)
        pid=str(c['id']);p=a['players'][pid];m=media[pid]
        if single:
            paste(im,m['photo'],(112,y+145,430,500))
            paste(im,m['crest'],(119,y+25,90,90))
            d=ImageDraw.Draw(im)
            text(d,(238,y+40),p['team'],29,MUTED,590)
            text(d,(864,y+139),c['metric'],118,accent,327,'rt')
            metriclabel='MODEL xPTS' if 'MODEL' in c['label'] else ('EXPECTED MINUTES' if 'PROJECTED' in c['label'] else 'FPL POINTS')
            text(d,(864,y+270),metriclabel,24,MUTED,320,'rt')
            text(d,(120,y+586),p['name'],66,WHITE,720)
            for k,line in enumerate(wrap(d,c['label'],718,25)):
                text(d,(123,y+674+k*33),line,25,accent,718)
            stats=c.get('stats',[])[:3]
            if len(stats)>1:
                for k,(label,value) in enumerate(stats):
                    x=122+k*251
                    text(d,(x,y+743),value,39,WHITE,220)
                    text(d,(x,y+797),label.upper(),21,MUTED,220)
        else:
            paste(im,m['photo'],(95,y+38,254,325));paste(im,m['crest'],(786,y+25,75,75))
            d=ImageDraw.Draw(im)
            text(d,(371,y+47),p['name'],43,WHITE,393)
            text(d,(373,y+110),p['team'],25,MUTED,390)
            text(d,(371,y+160),c['metric'],92,accent,425)
            for k,line in enumerate(wrap(d,c['label'],440,25)):
                text(d,(374,y+285+k*31),line,25,MUTED,440)
    layer=Image.new('RGBA',im.size);d=ImageDraw.Draw(layer)
    d.rounded_rectangle((55,1422,916,1644),radius=26,fill=(4,11,23,242),outline='#304963',width=2)
    text(d,(88,1440),'THE TAKEAWAY',20,accent,740)
    lines=wrap(d,caption,759,43)
    if len(lines)>2:raise ValueError('Caption overflow')
    for k,line in enumerate(lines):text(d,(486,1485+k*54),line,43,WHITE,759,'mt')
    text(d,(486,1597),f'{i+1:02} / 08   •   FPL VORTEX',22,MUTED,790,'mt')
    text(d,(486,1680),a['data_label'],23,accent,810,'mt')
    text(d,(486,1722),'Model calibration unverified' if i>=5 else 'Confirmed official FPL results',20,MUTED,810,'mt')
    im=Image.alpha_composite(im,layer).convert('RGB')
    for box in [(0,0,400,170),(804,0,W,170),(0,1780,W,H)]:
        if im.crop(box).tobytes()!=original.crop(box).tobytes():raise ValueError('Locked branding changed')
    return im
