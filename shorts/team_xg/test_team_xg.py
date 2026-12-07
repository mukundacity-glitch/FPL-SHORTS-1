import unittest
from datetime import datetime,timezone
from PIL import Image
from data import engine
from produce import scenes,allocate,TOTAL,board,speech_identity
from tts_narration import prepare_tts
from publish import slot,edition

class Tests(unittest.TestCase):
    def test_source_and_branding(self):
        self.assertEqual(len(engine.HASHES),4)
        self.assertEqual(engine._template_canvas('green').size,(2160,3840))
        self.assertEqual(engine.OUTPUT_SIZE,(2160,3840))
    def test_original_calculation(self):
        boot={'teams':[dict(id=1,name='Club',short_name='CLB',code=1)],'elements':[
            dict(id=1,team=1,element_type=4,expected_goals='1.0',goals_scored=2,web_name='Player'),
            dict(id=2,team=1,element_type=3,expected_goals='0.5',goals_scored=0,web_name='Other')]}
        df,cats=engine.mix_fpl_position(boot)
        shares,cats=engine.prepare(df,cats)
        self.assertAlmostEqual(shares.iloc[0].xg_total,1.5)
        self.assertAlmostEqual(shares.iloc[0].forwards,100/1.5)
    def test_all_club_narration_and_geometry(self):
        rows=[dict(id=i,name=f'Club {i}',xg=1.0,goals=1,delta=0,shares={'forwards':100},players=[{'name':'Player'}]) for i in range(1,21)]
        ep=dict(rows=rows,gameweek=14,pending_matches=False)
        chapters=scenes(ep)
        self.assertEqual([s['id'] for s in chapters],[None]+list(range(1,21))+[None])
        self.assertEqual(sum(allocate([5]*22)),TOTAL)
        with self.assertRaises(ValueError):allocate([10]*22)
        base=Image.new('RGB',(1080,1920),'white')
        self.assertEqual(board(ep,chapters[0],base,base,{},1).tobytes(),base.tobytes())
        pic=board(ep,chapters[1],base,base,{},1)
        self.assertEqual(pic.crop((0,0,1080,224)).tobytes(),base.crop((0,0,1080,224)).tobytes())
    def test_official_initialled_web_name(self):
        ep={'rows':[{'id':1,'players':[{'id':17,'name':'N.Jackson'}]}]}
        scene={'id':1,'speech':'N.Jackson leads.'}
        self.assertTrue(prepare_tts(scene['speech'],speech_identity(ep,scene))['validation_passed'])
    def test_thursday_slot(self):
        for month,day,hour in [(12,10,12),(7,9,11)]:
            due=slot(datetime(2026,month,day,9,tzinfo=timezone.utc))
            self.assertEqual(due.astimezone(timezone.utc).hour,hour)
            self.assertEqual(edition(due),edition(due))
if __name__=='__main__':unittest.main()
