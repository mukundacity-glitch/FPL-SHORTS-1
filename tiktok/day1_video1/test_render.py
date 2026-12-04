import copy, unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import requests
from PIL import Image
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
    def test_restored_master_hash_and_branding(self):
        master=render.ROOT/'assets/master.png'
        self.assertEqual(render.sha(master),render.MASTER_SHA)
        base,original=render.template('GAMEWEEK REVIEW',master)
        for box in [(0,0,400,170),(804,0,1080,170),(0,1780,1080,1920)]:
            self.assertEqual(base.crop(box).tobytes(),original.crop(box).tobytes())
    def test_changed_master_rejected(self):
        with TemporaryDirectory() as tmp:
            master=Path(tmp)/'master.png'
            master.write_bytes((render.ROOT/'assets/master.png').read_bytes()+b'changed')
            with self.assertRaises(RuntimeError):render.template('GAMEWEEK REVIEW',master)
    def test_card_layouts_preserve_branding(self):
        base,original=render.template('GAMEWEEK REVIEW',render.ROOT/'assets/master.png')
        self.episode['gameweek']=1
        with TemporaryDirectory() as tmp:
            # Offline layout fixture only; production still requires official image receipts.
            image=Path(tmp)/'fixture.png'
            Image.new('RGBA',(100,100),(100,100,100,255)).save(image)
            media={'1':{'photo':str(image),'crest':str(image)}}
            for count in (1,2):
                with self.subTest(cards=count):
                    scene={'title':'LAYOUT CHECK','cards':[{'id':1,'metric':'10','label':'TEST POINTS'} for _ in range(count)]}
                    result=render.frame(self.episode,scene,0,media,base,original,'Layout test')
                    self.assertEqual(result.size,(1080,1920))
                    for box in [(0,0,400,170),(804,0,1080,170),(0,1780,1080,1920)]:
                        self.assertEqual(result.crop(box).tobytes(),original.crop(box).tobytes())
    def test_studio_layout_preserves_locked_branding(self):
        self.episode.update(gameweek=1,visual_style='studio-v2',data_label='TEST DATA ONLY')
        base,original=render.template('GAMEWEEK REVIEW',render.ROOT/'assets/master.png')
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'fixture.png'
            Image.new('RGBA',(100,100),(100,100,100,255)).save(path)
            media={'1':{'photo':str(path),'crest':str(path)}}
            for count in (1,2):
                scene={'title':'STUDIO LAYOUT','cards':[{'id':1,'metric':'10','label':'TEST POINTS'} for _ in range(count)]}
                result=render.frame(self.episode,scene,0,media,base,original,'Testing captions')
                for box in [(0,0,400,170),(804,0,1080,170),(0,1780,1080,1920)]:
                    self.assertEqual(result.crop(box).tobytes(),original.crop(box).tobytes())
if __name__=="__main__":unittest.main()
