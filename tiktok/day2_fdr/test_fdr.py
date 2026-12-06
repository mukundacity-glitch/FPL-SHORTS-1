import unittest, asyncio
from unittest.mock import patch, AsyncMock
from build import ranked,select_players,scripts
from source_style import metric_band,metric_text
from produce import allocate, page_for, TOTAL, BOARD_END, W, board, card, synth_fdr, VOICE, WC_FH_RYAN_PROFILE, RYAN_TEMPO, CARD_X, CARD_Y, CARD_W, CARD_H, PLAYER_BOARD_END
from PIL import Image
from tempfile import TemporaryDirectory
from pathlib import Path
from datetime import datetime,timezone

def fixture():
    teams=[dict(id=i,code=i,name=f'Club {i:02}',short_name=f'C{i:02}') for i in range(1,21)]
    rows=[]
    for gw in range(15,23):
        for i in range(1,21,2):
            for t,o,v in ((i,i+1,'H'),(i+1,i,'A')):
                rows.append(dict(fixture_id=gw*100+i,team_id=t,opponent_id=o,team=f'Club {t:02}',opponent=f'C{o:02}',venue=v,
                   gameweek=gw,overall_fdr=1+(t-1)/5,projected_goals=1.5,cs_probability=.4,kickoff='2026-12-12T15:00:00Z'))
    return dict(teams=teams,rows=rows)

class TestFdr(unittest.TestCase):
    def test_original_bands_and_rounding(self):
        self.assertEqual(metric_band('fdr',2.65),'green')
        self.assertEqual(metric_band('goals',1.05),'grey')
        self.assertEqual(metric_text('cs',.405),'40%')
        self.assertEqual(metric_band('cs',.41),'green')
    def test_twenty_clubs_eight_weeks_and_top_bottom(self):
        g=ranked(fixture(),list(range(15,23)))
        self.assertEqual(len(g),20)
        self.assertEqual([t['id'] for t in g[:5]],list(range(1,6)))
        self.assertEqual([t['id'] for t in g[-3:]],[18,19,20])
        self.assertEqual(g[0]['goals'],12)
        self.assertEqual(page_for({'teams':g},{'team':20}),1)
        self.assertLess(BOARD_END,W)
    def test_blank_week_not_ranked_as_easy(self):
        p=fixture();p['rows']=[r for r in p['rows'] if not(r['gameweek']==15 and r['team_id'] in (1,2))]
        g=ranked(p,[15]);self.assertEqual(len(g),18)
        self.assertNotIn(1,[t['id'] for t in g])
    def test_timeline_exact_three_minutes(self):
        frames=allocate([4.1]*26)
        self.assertEqual(sum(frames),TOTAL)
        self.assertTrue(all(f>=4.7*30-1 for f in frames))
        with self.assertRaises(ValueError):allocate([181])
    def test_both_native_pages_and_card_geometry(self):
        g=ranked(fixture(),list(range(15,23)))
        ep={'weeks':list(range(15,23)),'teams':g,'gameweek':15}
        with TemporaryDirectory() as root:
            p=Path(root)/'badge.png';Image.new('RGBA',(100,100),'#5ce4ff').save(p)
            crests={t['id']:p for t in g}
            base=Image.new('RGB',(1080,1920),'#051126')
            for s in ({'page':0},{'page':1},{'team':20,'next':True}):
                image=board(ep,s,base,crests)
                self.assertEqual(image.size,(1080,1920))
            player=dict(id=123,name='Fixture Player',position='MID',price=7.5,next_xpts=5.12,next_xmins=85,ownership=20)
            image=card(ep,player,{'123':{'photo':p,'crest':p}})
            self.assertEqual(image.size,(410,650))
            self.assertEqual(image.mode,'RGBA')
    def test_exact_wc_fh_fixture_profile_and_tempo(self):
        before=dict(VOICE['fixed'])
        self.assertEqual(VOICE['voice'],'en-GB-RyanNeural')
        self.assertEqual(WC_FH_RYAN_PROFILE,{'rate':'+16%','pitch':'+4Hz','volume':'+0%'})
        self.assertEqual(RYAN_TEMPO,1.1)
        async def speech(scene,path,bootstrap):
            self.assertEqual(VOICE['fixed'],WC_FH_RYAN_PROFILE)
            path.write_bytes(b'test')
            return [(1.1,.55,'Ryan')]
        with TemporaryDirectory() as root, patch('produce.synth',side_effect=speech), patch('produce.run') as ffmpeg:
            audio=Path(root)/'speech.mp3'
            timings=asyncio.run(synth_fdr({'speech':'Ryan'},audio,{}))
            self.assertEqual(timings,[(1.0,.5,'Ryan')])
            self.assertIn('atempo=1.1',ffmpeg.call_args.args)
            self.assertEqual(VOICE['fixed'],before)
    def test_card_has_a_separate_animation_lane(self):
        self.assertGreater(CARD_Y,PLAYER_BOARD_END)
        self.assertLess(CARD_Y+CARD_H,1450)
        self.assertGreaterEqual(CARD_X,0)
        self.assertLessEqual(CARD_X+CARD_W,W)
        g=ranked(fixture(),list(range(15,23)))
        ep={'weeks':list(range(15,23)),'teams':g,'gameweek':15}
        with TemporaryDirectory() as root:
            p=Path(root)/'badge.png';Image.new('RGBA',(100,100),'#5ce4ff').save(p)
            base=Image.new('RGB',(1080,1920),'#051126')
            image=board(ep,{'team':20,'player':123,'next':True},base,{t['id']:p for t in g})
            self.assertEqual(image.crop((0,CARD_Y,W,CARD_Y+CARD_H)).tobytes(),base.crop((0,CARD_Y,W,CARD_Y+CARD_H)).tobytes())
            self.assertNotEqual(image.crop((30,360,BOARD_END,465)).tobytes(),base.crop((30,360,BOARD_END,465)).tobytes())
    def test_invalid_source_not_silently_repaired(self):
        p=fixture();p['rows'][0]['cs_probability']=1.1
        with self.assertRaises(ValueError):ranked(p,list(range(15,23)))

if __name__=='__main__':unittest.main()
