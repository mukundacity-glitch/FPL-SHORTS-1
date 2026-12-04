"""Spoken-only FPL normalization. No network calls or display-text mutations."""
import re
VERSION = 'spoken-fpl-v7-audio-exact-web-name'
VOICE = 'en-GB-RyanNeural'
PROFILE = {'rate': '+7%', 'pitch': '+0Hz', 'volume': '+0%'}
CLUBS = dict(zip('ARS BHA MCI MUN LIV CHE NEW TOT AVL WHU FUL EVE BRE CRY BOU NFO WOL LEI IPS SOU SUN LEE BUR SHU'.split(), ['Arsenal','Brighton','Manchester City','Manchester United','Liverpool','Chelsea','Newcastle United','Tottenham Hotspur','Aston Villa','West Ham United','Fulham','Everton','Brentford','Crystal Palace','Bournemouth','Nottingham Forest','Wolverhampton Wanderers','Leicester City','Ipswich Town','Southampton','Sunderland','Leeds United','Burnley','Sheffield United']))
TERMS = {'xGI':'expected goal involvement','xG':'expected goals','xA':'expected assists','xPts':'expected points','xP':'expected points','FDR':'fixture difficulty rating','CS':'clean-sheet potential','PPM':'points per million','DGW':'Double Gameweek','BGW':'Blank Gameweek','GW':'Gameweek','BB':'Bench Boost','FH':'Free Hit','WC':'Wildcard','VC':'vice-captain','mins':'minutes','apps':'appearances','app':'appearance','xMins':'expected minutes','xMINS':'expected minutes','DEFCON':'defensive contribution','GKP':'goalkeeper','GK':'goalkeeper','DEF':'defender','MID':'midfielder','FWD':'forward','FPL':'Fantasy Premier League'}
ONES = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split()
TENS = 'zero ten twenty thirty forty fifty sixty seventy eighty ninety'.split()
def number(value):
    value = str(value).replace(',', '')
    if '.' in value:
        a,b=value.split('.',1)
        return number(a)+' point '+' '.join(ONES[int(c)] for c in b)
    n=int(value)
    if n<0:return 'minus '+number(-n)
    if n<20:return ONES[n]
    if n<100:return TENS[n//10]+(' '+number(n%10) if n%10 else '')
    for scale,label in ((1000000000,'billion'),(1000000,'million'),(1000,'thousand'),(100,'hundred')):
        if n>=scale:return number(n//scale)+' '+label+(' '+('and ' if scale==100 else '')+number(n%scale) if n%scale else '')
def prepare_tts(original, bootstrap=None, player_ids=()):
    original=str(original); text=original; changes=[]; unresolved=[]
    def sub(pattern, replacement, flags=0):
        nonlocal text
        def apply(m):
            new=replacement(m) if callable(replacement) else m.expand(replacement)
            if new!=m.group():changes.append({'original':m.group(),'replacement':new})
            return new
        text=re.sub(pattern,apply,text,flags=flags)
    bootstrap=bootstrap or {}; clubs=dict(CLUBS)
    for team in bootstrap.get('teams',[]):
        if team.get('short_name') and team.get('name'):
            code=team['short_name']; clubs[code]=CLUBS.get(code,team['name'])
    scope={int(player_id) for player_id in player_ids if str(player_id).isdigit()}
    names_by_alias={}
    for player in bootstrap.get('elements',[]):
        player_id=player.get('id')
        first=str(player.get('first_name') or '').strip()
        surname=str(player.get('second_name') or '').strip()
        web=str(player.get('web_name') or '').strip()
        if not (first and surname and web):
            continue
        # Preserve the precise official FPL web_name, including meaningful initials.
        preferred=web
        first_token=first.split()[0]
        last_token=surname.split()[-1]
        aliases={
            first+' '+surname,
            first_token+' '+surname,
            first_token+' '+last_token,
            first_token+' '+web,
            first_token[0]+'. '+surname,
            first_token[0]+'. '+web,
            first_token[0]+'.'+web,
            first_token[0]+'. '+last_token,
            first_token[0]+'.'+last_token,
            web,
        }
        for alias in aliases:
            alias=alias.strip()
            if alias and alias!=preferred:
                names_by_alias.setdefault(alias,[]).append((player_id,preferred))
    spoken_aliases={}
    for alias,candidates in names_by_alias.items():
        # Prefer the current scene when an alias represents multiple players.
        scoped=[(player_id,name) for player_id,name in candidates if player_id in scope]
        # Cues carry player IDs. Only use them to resolve duplicate aliases;
        # full names outside that scope can still appear in comparative sentences.
        applicable=scoped if scoped else candidates
        replacements={preferred for _,preferred in applicable}
        if len(replacements)==1:
            spoken_aliases[alias]=next(iter(replacements))
        elif re.search(r'(?<!\w)'+re.escape(alias)+r'(?!\w)',text):
            unresolved.append('Ambiguous player: '+alias)
    if spoken_aliases:
        alternatives=sorted(spoken_aliases,key=len,reverse=True)
        sub(r'(?<!\w)(?:'+'|'.join(map(re.escape,alternatives))+r')(?!\w)',lambda m:spoken_aliases[m[0]])
    # Do not let ordinary speech abbreviations re-expand a player name later.
    for player in bootstrap.get('elements',[]):
        player_id=player.get('id')
        if scope and player_id not in scope:
            continue
        web=str(player.get('web_name') or '').strip()
        first=str(player.get('first_name') or '').strip()
        surname=str(player.get('second_name') or '').strip()
        if not (web and first and surname):
            continue
        longer={first+' '+surname, first.split()[0]+' '+surname,
                first.split()[0]+' '+surname.split()[-1], first.split()[0]+' '+web}
        for name in longer:
            if name!=web and re.search(r'(?<!\w)'+re.escape(name)+r'(?!\w)',text):
                unresolved.append('Unshortened player: '+name)
    sub(r'\bFPL\s+VORTEX\b','F P L Vortex')
    sub(r'\bVORTEX\b','Vortex')
    sub(r'\b(HOLD|PLAY|WAIT)\b',lambda m:m[0].lower())
    sub(r'\b(xGI|xG|xA|xPts|xP)\s*/\s*90\b',lambda m:TERMS[m[1]]+' per ninety minutes')
    codes='(?:'+'|'.join(map(re.escape,sorted(clubs,key=len,reverse=True)))+')'
    sub(r'\b('+codes+r')\s*(?:v(?:s)?\.?\s*|(?=\s)\s+)('+codes+r')\b',lambda m:clubs[m[1]]+' at home to '+clubs[m[2]])
    sub(r'\b('+codes+r')\s*[\[(]\s*([HA])\s*[\])]',lambda m:clubs[m[1]]+(' at home' if m[2]=='H' else ' away'))
    sub(r'\b('+codes+r')\s+([HA])\b',lambda m:clubs[m[1]]+(' at home' if m[2]=='H' else ' away'))
    sub(r'\b(?:DGW|BGW|GW)\s*(\d+)\b',lambda m:TERMS[re.match('[A-Z]+',m[0])[0]]+' '+number(m[1]))
    sub(r'£\s*(\d+(?:\.\d+)?)\s*(?:[mM]\b|million\b)(?:\s+(?:in the bank|ITB))?',lambda m:('zero million pounds in the bank' if float(m[1])==0 else number(m[1])+' million pounds'))
    sub(r'\b([1-5])-([1-5])-([1-5])\b(?:\s+formation)?',lambda m:' '.join(number(m[i]) for i in (1,2,3))+' formation')
    sub(r'\b(\d+(?:\.\d+)?)%',lambda m:number(m[1])+' percent')
    for token,spoken in sorted({**TERMS,**clubs}.items(),key=lambda pair:-len(pair[0])):
        sub(r'(?<!\w)'+re.escape(token)+r'(?!\w)',spoken)
    sub(r'(?<!\w)C(?=\s*[:=]|\s*\))','captain')
    sub(r'(?m)^C(?=\s+[A-Z])','captain')
    sub(r'\(C\)', '(captain)')
    sub(r'\b\d+\.\d+\b',lambda m:number(m[0]))
    sub(r'(?i)\b(Gameweek)\s+(\d+)\b',lambda m:m[1]+' '+number(m[2]))
    sub(r'\b\d+\b',lambda m:number(m[0]))
    sub(r'<[^>]+>',' ')
    sub(r'\.{2,}|…','.')
    sub(r'[;\n]+','. ')
    sub(r'\s+',' ')
    text=text.strip()
    # Break comma lists into at most three items per sentence.
    sentences=re.split(r'(?<=[.!?])\s+',text)
    normalized=[]
    for sentence in sentences:
        pieces=sentence.split(', ')
        if len(pieces)>3:
            sentence='. '.join(', '.join(pieces[i:i+3]) for i in range(0,len(pieces),3))
        if len(sentence.split())>40:
            sentence=re.sub(r',?\s+(and|but|while|because)\s+',lambda m:'. '+m[1].capitalize()+' ',sentence,count=1)
        normalized.append(sentence)
    cleaned=' '.join(normalized)
    if cleaned!=text:changes.append({'original':text,'replacement':cleaned})
    text=cleaned
    for token in {**TERMS,**clubs}:
        if re.search(r'(?<!\w)'+re.escape(token)+r'(?!\w)',text):unresolved.append(token)
    # Initialled official web names are valid player names, not unresolved codes.
    official_web_names={str(p.get('web_name') or '').strip() for p in bootstrap.get('elements',[])}
    unresolved += [candidate for candidate in re.findall(r'\b(?:[A-Z]\.\s*)+[A-Z][\w’\'-]+',text)
                   if candidate not in official_web_names]
    unresolved+=re.findall(r'\b[A-Z]{2,5}\s*(?:\([HA]\)|\bv\b\s*[A-Z]{2,5})',text)
    # Unknown uppercase codes/acronyms fail closed instead of being guessed.
    unresolved+=re.findall(r'\b[A-Z]{2,}\b',text)
    unresolved=list(dict.fromkeys(unresolved))
    return {'original_narration':original,'tts_cleaned_narration':text,'replacements_applied':changes,'unresolved_tokens':unresolved,'validation_passed':not unresolved}
