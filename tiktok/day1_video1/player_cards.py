"""Original native 2160x3840 player cards, using a 1080-unit design grid."""
from PIL import Image,ImageDraw,ImageFont,ImageOps
from visuals import PALETTES

SCALE=2
SIZE=(2160,3840)
WHITE='#f5f8ff';MUTED='#b8cbe0';NAVY='#06182d'


class Painter:
    def __init__(self,image):self.image=image;self.draw=ImageDraw.Draw(image)
    def box(self,rect,fill,outline=None,radius=18,width=2):
        self.draw.rounded_rectangle(tuple(round(v*SCALE) for v in rect),radius=radius*SCALE,fill=fill,outline=outline,width=width*SCALE)
    def text(self,xy,value,size=36,color=WHITE,maxw=900,anchor=None,bold=True):
        from render import BOLD,FONT
        value=str(value)
        while size>=22:
            font=ImageFont.truetype(BOLD if bold else FONT,round(size*SCALE))
            if self.draw.textlength(value,font=font)<=maxw*SCALE:break
            size-=1
        if self.draw.textlength(value,font=font)>maxw*SCALE:raise ValueError('4K card text overflow: '+value)
        self.draw.text(tuple(round(v*SCALE) for v in xy),value,font=font,fill=color,anchor=anchor)
    def photo(self,path,rect):
        x,y,w,h=rect
        with Image.open(path) as p:
            p=ImageOps.contain(p.convert('RGBA'),(w*SCALE,h*SCALE),Image.Resampling.LANCZOS)
            self.image.paste(p,(int(x*SCALE+(w*SCALE-p.width)/2),int(y*SCALE+(h*SCALE-p.height)/2)),p)


def display(value,precision=0):
    if value is None:return 'N/A'
    return f'{value:.{precision}f}'


def metrics(player,episode):
    s=player['season_stats'];gw=episode['gameweek'];nxt=episode['next_gameweek']
    cells=[('Season pts',display(s['total_points'])),('Apps (starts)',f"{int(s['appearances'])} ({int(s['starts'])})"),
           ('Minutes',display(s['minutes'])),(f'GW{nxt} xPTS',display(player['next_xpts'],2)),
           (f'GW{nxt} xMins',display(player['next_xmins'],1)),(f'GW{gw} pts',display(player.get('round_points')))]
    if player['position_id']==1:
        cells += [('Saves',display(s['saves'])),('Clean sheets',display(s['clean_sheets'])),
                  ('Conceded',display(s['goals_conceded'])),('xGC',display(s['expected_goals_conceded'],2)),
                  ('Pen saves',display(s['penalties_saved'])),('Bonus',display(s['bonus']))]
    elif player['position_id']==2:
        cells += [('Goals',display(s['goals_scored'])),('Assists',display(s['assists'])),
                  ('Clean sheets',display(s['clean_sheets'])),('xG',display(s['expected_goals'],2)),
                  ('xA',display(s['expected_assists'],2)),('DefCon',display(s['defensive_contribution']))]
    else:
        cells += [('Goals',display(s['goals_scored'])),('Assists',display(s['assists'])),
                  ('xG',display(s['expected_goals'],2)),('xA',display(s['expected_assists'],2)),
                  ('xGI',display(s['expected_goal_involvements'],2)),('DefCon',display(s['defensive_contribution']))]
    return cells


def frame(episode,scene,index,media,base,original,caption):
    from render import BOLD
    im=base.resize(SIZE,Image.Resampling.LANCZOS).convert('RGB')
    scaled=original.resize(SIZE,Image.Resampling.LANCZOS)
    locked=[(0,0,400,170),(804,0,1080,170),(0,1780,1080,1920)]
    # Restore protected regions after resampling to avoid interpolation across their edges.
    for b in locked:
        box=tuple(v*SCALE for v in b);im.paste(scaled.crop(box),(box[0],box[1]))
    p=Painter(im)
    accent,_=PALETTES[episode['gameweek']%len(PALETTES)]
    p.text((54,204),f"SEASON GW1–{episode['season_through']}  •  GW{episode['gameweek']} "+('FINAL' if episode['review_confirmed'] else 'PROVISIONAL'),28,accent,970)
    title=scene['title']
    words=title.split();lines=[];line=''
    for word in words:
        test=(line+' '+word).strip()
        font=ImageFont.truetype(BOLD,80)
        if line and p.draw.textlength(test,font=font)>970*SCALE:lines.append(line);line=word
        else:line=test
    if line:lines.append(line)
    if len(lines)>2:raise ValueError('4K title too long')
    for k,line in enumerate(lines):p.text((54,250+k*44),line,40,WHITE,970)
    key=str(scene['cards'][0]['id']);player=episode['players'][key];asset=media[key]
    p.box((44,350,1036,1517),'#08213b',accent,radius=25)
    p.box((58,364,1022,697),'#0b3055',radius=20)
    if asset['photo'] is None:
        p.photo(asset['crest'],(172,408,165,165))
        p.text((254,600),'Official photo',28,MUTED,350,'mt')
        p.text((254,640),'unavailable',28,MUTED,350,'mt')
    else:
        p.photo(asset['photo'],(72,373,365,324))
    p.text((459,378),player['name'],67,WHITE,546)
    p.photo(asset['crest'],(460,472,76,76))
    p.text((550,492),player['team'],34,WHITE,450)
    p.text((459,557),f"{player['position']}   £{player['price']:.1f}m",43,accent,540)
    p.text((459,619),f"Owned {player['ownership']:.1f}%",32,WHITE,540)
    p.text((1004,625),f"EO {player['eo']:.1f}%",32,accent,270,'rt')
    p.text((1004,666),player['eo_label']+f" • GW{episode['gameweek']}",23,MUTED,540,'rt')
    p.text((66,718),'NEXT FIXTURES',29,WHITE,500)
    p.text((1011,721),'Official FDR',24,MUTED,400,'rt')
    colors={1:'#b5e7d4',2:'#b5e7d4',3:'#e0e6ed',4:'#f6adbe',5:'#ff758a'}
    for k,fixture in enumerate(asset['fixtures'][:5]):
        x=65+k*193;opponents=fixture['opponents'];difficulty=max((o.get('difficulty') or 3 for o in opponents),default=3)
        p.box((x,765,x+181,917),colors[difficulty],radius=13)
        p.text((x+90,773),f"GW{fixture['gameweek']}",25,NAVY,170,'mt')
        if not opponents:
            p.text((x+90,832),'BLANK',28,NAVY,170,'mt')
        elif len(opponents)==1:
            o=opponents[0];p.photo(o['crest'],(x+62,813,56,56))
            p.text((x+90,876),f"{o['short_name']} ({o['venue']})",27,NAVY,172,'mt')
        else:
            for j,o in enumerate(opponents[:2]):
                p.photo(o['crest'],(x+18+j*83,811,48,48));p.text((x+43+j*83,874),o['short_name'],22,NAVY,81,'mt')
    cells=metrics(player,episode)
    swatches=['#2299ba','#6e59be','#b57924','#37845a','#5778d0','#9f526b']
    for k,(label,value) in enumerate(cells):
        x=65+(k%3)*322;y=942+(k//3)*139
        p.box((x,y,x+308,y+125),'#f0f5fa',radius=15)
        p.box((x,y,x+8,y+125),swatches[k%len(swatches)],radius=4,width=0)
        p.text((x+20,y+10),label,34,'#39516b',272)
        p.text((x+20,y+53),value,58,'#08213b',272)
    p.box((44,1550,1036,1703),'#051326','#2a4a65',radius=22)
    words=caption.split();lines=[];line=''
    for word in words:
        test=(line+' '+word).strip();font=ImageFont.truetype(BOLD,88)
        if line and p.draw.textlength(test,font=font)>932*SCALE:lines.append(line);line=word
        else:line=test
    if line:lines.append(line)
    if len(lines)>2:raise ValueError('4K captions overflow')
    for k,line in enumerate(lines):p.text((540,1573+k*53),line,44,WHITE,932,'mt')
    p.text((540,1680),f'{index+1:02} / 08   •   FPL VORTEX',22,MUTED,960,'mt')
    note='DefCon = qualifying actions' if player['position_id']!=1 else 'xGC = expected goals conceded'
    p.text((540,1730),note+' • Forecasts are estimates',25,MUTED,1000,'mt')
    for b in locked:
        box=tuple(v*SCALE for v in b)
        if im.crop(box).tobytes()!=scaled.crop(box).tobytes():raise ValueError('4K locked branding changed')
    return im
