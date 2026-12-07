"""Run the uploaded notebook's exact definition cells in their original order.
No notebook execution cells, Drive delivery, or QA data are run.
"""
from pathlib import Path
import hashlib
SOURCE=Path(__file__).resolve().parent/'source'
HASHES={
 '03_setup.py':'9e7be132ce5c9a9fe5400b35f7f31936992b9ddba97e304b62df5fd867d33edf',
 '05_defcon.py':'281abb8248aafe2b384322b9355a816216411e9b0502498d5c0a7dcaa087c448',
 '07_game_state.py':'638995347bd4a9bc29ca06ef42eee60af15e173162adaccb220b3a4f71d174f2',
 '09_unified.py':'7adf58191a95261b4ed1cef1431d89aadfdf906960c31cbed414b97e308d2319',
}
for filename,expected in HASHES.items():
    path=SOURCE/filename
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected:raise ValueError('Notebook source modified: '+filename)
    exec(compile(raw,str(path),'exec'),globals())
