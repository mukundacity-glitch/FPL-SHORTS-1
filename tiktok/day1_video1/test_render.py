import copy, unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import requests
import render
from tts_narration import prepare_tts

class Contract(unittest.TestCase):
    def setUp(self):
        scene=dict(seconds=11,profile="fixed",cards=[dict(id=1)],evidence=["test evidence"])
        self.episode=dict(source_project="mukundacity-glitch/FPL-VORTEX-YOUTUBE-POST",schema_version=1,publish_enabled=False,archived=True,players={"1":dict(code=1,team_code=1,name="Test player",team="Test team")},slides=[copy.deepcopy(scene) for _ in range(8)])
        self.episode["slides"][0]["seconds"]=13
    def test_duration(self):
        render.validate(self.episode,"test evidence")
        self.episode["slides"][0]["seconds"]=12
        with self.assertRaises(ValueError): render.validate(self.episode,"test evidence")
    def test_missing_evidence(self):
        with self.assertRaises(ValueError): render.validate(self.episode,"unrelated")
    def test_publication_blocked(self):
        self.episode["publish_enabled"]=True
        with self.assertRaises(ValueError): render.validate(self.episode,"test evidence")
    def test_missing_photo(self):
        with TemporaryDirectory() as tmp,patch.object(render,"download_image",side_effect=requests.ConnectionError("test")):
            with self.assertRaisesRegex(RuntimeError,"Mandatory official photo"):render.assets(self.episode,Path(tmp))
    def test_voice(self):
        self.assertEqual(render.VOICE["voice"],"en-GB-RyanNeural")
        self.assertEqual(render.VOICE["fixed"],dict(rate="+7%",pitch="+0Hz",volume="+0%"))
        self.assertEqual(render.VOICE["intro"],dict(rate="+16%",pitch="+4Hz",volume="+0%"))
        self.assertTrue(prepare_tts("GW14 expected points")["validation_passed"])
    def test_missing_template(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):render.template("GAMEWEEK REVIEW",Path(tmp)/"master.png")
if __name__=="__main__":unittest.main()
