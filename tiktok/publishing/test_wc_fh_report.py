"""Offline tests of the original notebook report contract. Synthetic fixture, never publish."""
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile
from wc_fh_report import read_plan, same_player_name

def report_fixture(target, chip, mismatch=False):
    label, visual = ("Free Hit","fh_squad_plan") if chip=="free_hit" else ("Wildcard","wc_squad_plan")
    weeks=[17] if chip=="free_hit" else [17,18,19,20,21,22]
    squad=[]
    for pos,count in (("GK",2),("DEF",5),("MID",5),("FWD",3)):
        for _ in range(count):
            pid=len(squad)+1
            squad.append(dict(id=pid,name=f"Fixture {pid}",position=pos,club="TEST",team_id=1,
                              photo_code=pid,cost_units=50,projected_points=4.5,
                              weekly_points={str(gw):4.5 for gw in weeks}))
    selected=[dict(id=p["id"],name=p["name"],position=p["position"],club=p["club"],price_tenths=50) for p in squad]
    ids=[1,3,4,5,8,9,10,11,13,14,15]
    xi=[p for p in squad if p["id"] in ids]
    lineups=[dict(gameweek=gw,starting_xi=xi,formation="3-4-3",captain_id=13,vice_captain_id=14,
                  xi_xpts=49.5,captain_adjusted_xpts=54) for gw in weeks]
    plan=dict(next_gw=17,analysis_gws=weeks,squad=squad,starting_xi=xi,formation="3-4-3",
              captain=squad[12],vice_captain=squad[13],xi_xpts=49.5,captain_adjusted_xpts=54,
              gameweek_plans=lineups,data_health={"valid":True})
    evidence=dict(gameweek=17,model_version="fixture-model",data_hash="fixture-hash",xi_xpts=49.5,
                  squad=[dict(player_id=p["id"],expected_points=5.5 if mismatch and p["id"]==1 else 4.5) for p in squad])
    scenes=[dict(gameweek=17,visual_type=x) for x in ["intro","fixtures","captain"]]
    scenes.append(dict(gameweek=17,visual_type=visual,squad_plan=plan,projection_evidence=evidence))
    with ZipFile(target,"w") as z:
        z.writestr("source.json",json.dumps(dict(notebook_sha256="fixture",mode="Final")))
        z.writestr(f"data/selection_{chip}.json",json.dumps(dict(chip=label,selection="Auto",players=selected,
                    selected_ids=[p["id"] for p in selected],total_cost_millions=75)))
        z.writestr(f"analysis/{chip}_auto_scene_manifest.json",json.dumps(scenes))

class ReportContract(unittest.TestCase):
    def test_original_free_hit_and_wildcard_shapes(self):
        with tempfile.TemporaryDirectory() as folder:
            for chip,horizon in [("free_hit",1),("wildcard",6)]:
                path=Path(folder)/f"{chip}.zip";report_fixture(path,chip)
                plan=read_plan(path,chip,17)
                self.assertEqual(len(plan["weeks"]),horizon)
                self.assertEqual(plan["lineups"][0]["captain_adjusted_xpts"],54)
                self.assertEqual(plan["model"],"fixture-model")
    def test_display_alias_only(self):
        self.assertTrue(same_player_name("Bruno Fernandes","B.Fernandes"))
        self.assertTrue(same_player_name("Konstantinos Tzolakis","K. Tzolakis"))
        self.assertFalse(same_player_name("Bruno Fernandes","M.Fernandes"))
        self.assertFalse(same_player_name("Bruno Fernandes","B.Silva"))
        self.assertFalse(same_player_name("",""))
    def test_wrong_gameweek_blocks(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"r.zip";report_fixture(path,"free_hit")
            with self.assertRaisesRegex(ValueError,"gameweek"):
                read_plan(path,"free_hit",18)
    def test_projection_disagreement_blocks(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"r.zip";report_fixture(path,"wildcard",True)
            with self.assertRaisesRegex(ValueError,"reconcile"):
                read_plan(path,"wildcard",17)

if __name__=="__main__":
    unittest.main()
