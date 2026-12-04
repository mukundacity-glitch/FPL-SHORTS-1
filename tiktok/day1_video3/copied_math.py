"""Load only audited calculation definitions from byte-identical owner source copies."""
import ast,hashlib,json
from pathlib import Path
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from csv import DictReader
from io import StringIO
from math import isfinite
from itertools import groupby
from urllib.parse import quote
ROOT=Path(__file__).resolve().parent
class RequiredInput(ValueError):pass
def integral(value):return int(float(value))
ARCHIVE='https://raw.githubusercontent.com/olbauday/FPL-Core-Insights/main/data'
manifest=json.loads((ROOT/'sources/vendor_manifest.json').read_text())
for file,names in [('weekly_analysis.py',{'archive_url','csv_rows','rounds_for','archive_rounds','number','player_totals','common_row','build_weekly_analysis'}),('scouting_rotation.py',{'profile_rows'})]:
    path=ROOT/'vendor'/file
    if hashlib.sha256(path.read_bytes()).hexdigest()!=manifest['files'][file]:raise ValueError('Copied source changed')
    tree=ast.parse(path.read_text());nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
    if len(nodes)!=len(names):raise ValueError('Missing copied function')
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),'exec'),globals())

# Import boundary for the copied builder's local Plan import; no Telegram publishing modules execute.
import sys,types
from dataclasses import dataclass
pkg=types.ModuleType('_vortex_copy');pkg.__path__=[];sys.modules['_vortex_copy']=pkg
plan_module=types.ModuleType('_vortex_copy.autonomous_content')
@dataclass
class Plan:
    task:str
    edition:str
    title:str
    caption:str
    gw:int
    players:list
    labels:list
    kind:str='players'
    extra:dict|None=None
plan_module.Plan=Plan;sys.modules[plan_module.__name__]=plan_module
__package__='_vortex_copy'
def season_id(snapshot,now):return snapshot.season
