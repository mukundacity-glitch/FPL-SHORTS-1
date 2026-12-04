import copy
import unittest
import test_build_episode
from social_copy import create_social_copy


class SocialCopyTests(unittest.TestCase):
    def setUp(self):
        fixtures=test_build_episode.EpisodeTests();fixtures.setUp()
        self.episode,_=fixtures.episode()

    def test_copy_matches_dynamic_gameweek_and_returns(self):
        copy=create_social_copy(self.episode)
        self.assertIn('GW20 Review',copy['title'])
        self.assertIn('GW21',copy['title'])
        self.assertIn('Player 1 19 points',copy['text'])
        self.assertEqual(len(copy['hashtags']),5)
        self.assertLessEqual(len(copy['text']),2200)
        self.assertEqual(copy['schedulingType'],'automatic')

    def test_retrieval_time_alone_does_not_make_new_content(self):
        updated=copy.deepcopy(self.episode)
        updated['source_snapshot_at']='2030-01-10T12:00:00+00:00'
        self.assertEqual(create_social_copy(updated)['content_sha256'],create_social_copy(self.episode)['content_sha256'])

    def test_new_metric_changes_content_identity(self):
        updated=copy.deepcopy(self.episode)
        updated['slides'][1]['cards'][0]['metric']='22'
        self.assertNotEqual(create_social_copy(updated)['content_sha256'],create_social_copy(self.episode)['content_sha256'])


if __name__=='__main__':unittest.main()
