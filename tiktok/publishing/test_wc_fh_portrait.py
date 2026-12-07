"""Offline renderer checks. Fixture values are synthetic and never publishable."""
import tempfile
import unittest
from pathlib import Path
from PIL import Image
from wc_fh_portrait import render, validate, W, H, VOICE_RATE, scene_seconds

def fixture():
    players=[]
    for pos,count in (("GK",2),("DEF",5),("MID",5),("FWD",3)):
        for _ in range(count):
            pid=len(players)+1
            players.append({"id":pid,"position":pos,"name":f"Test player {pid}","club":"TEST",
                            "weekly_points":{"17":4.5},"price_tenths":50})
    ids=[1,3,4,5,8,9,10,11,13,14,15]
    return {"chip":"Wildcard","model":"SYNTHETIC TEST ONLY","weeks":[17],"players":players,
            "lineups":[{"gameweek":17,"formation":"3-4-3","starting_xi":[{"id":p} for p in ids],
                         "captain_id":13,"vice_captain_id":14,"captain_adjusted_xpts":54}]}

class PortraitTest(unittest.TestCase):
    def test_native_scenes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); assets=root/"photos";assets.mkdir()
            for p in fixture()["players"]:
                Image.new("RGBA",(80,100),(180,80,140,255)).save(assets/f"{p['id']}.png")
            manifest=render(fixture(),root/"output",assets)
            self.assertEqual([m["kind"] for m in manifest],["xi","captain"])
            for scene in manifest:
                with Image.open(root/"output"/scene["file"]) as im:
                    self.assertEqual(im.size,(1080,1920))
                    self.assertEqual(im.mode,"RGB")
                self.assertEqual(scene["rate"],"+20%")
                self.assertTrue(scene["narration"])
    def test_audio_paced_scene_length(self):
        self.assertEqual(scene_seconds(10,10),11)
        self.assertGreaterEqual(scene_seconds(60,12),60*60/165)
        self.assertGreater(scene_seconds(350,150),150)
        with self.assertRaises(ValueError):scene_seconds(10,0)

    def test_bad_squad(self):
        p=fixture();p["players"].pop()
        with self.assertRaises(ValueError):validate(p)
    def test_invalid_captain(self):
        p=fixture();p["lineups"][0]["captain_id"]=2
        with self.assertRaises(ValueError):validate(p)
    def test_missing_photo(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError,"Missing verified player photo"):
                render(fixture(),Path(tmp)/"out",Path(tmp))
    def test_no_source_video(self):
        import inspect
        from wc_fh_portrait import pitch, captain, make_preview
        for func in (pitch,captain,make_preview):
            src=inspect.getsource(func)
            self.assertNotIn("atempo=",src)
            self.assertNotIn("crop=",src)
        self.assertEqual(VOICE_RATE,"+20%")

if __name__=="__main__":
    unittest.main()
