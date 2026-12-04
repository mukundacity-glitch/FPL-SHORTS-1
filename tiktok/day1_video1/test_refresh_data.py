import copy
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import requests
from refresh_data import refresh


class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.bootstrap = {'elements': [{'id': 1, 'code': 123, 'team': 1, 'web_name': 'Example'}],
                          'teams': [{'id': 1}, {'id': 2}], 'events': [{'id': 1}]}
        self.fixtures = [{'id': 1, 'team_h': 1, 'team_a': 2}]

    def session(self, fixtures=None, age='0'):
        session = Mock()
        responses = []
        for body in (self.bootstrap, self.fixtures if fixtures is None else fixtures):
            response = Mock(headers={'Age': age, 'Date': 'test-date'})
            response.content = json.dumps(body).encode()
            response.json.return_value = copy.deepcopy(body)
            responses.append(response)
        session.get.side_effect = responses
        return session

    def test_valid_pair_written_with_receipts(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'data/snapshot.json'
            snapshot = refresh(path, self.session())
            self.assertEqual(json.loads(path.read_text()), snapshot)
            self.assertFalse(snapshot['publish_enabled'])
            self.assertEqual(len(snapshot['receipts']['bootstrap']['sha256']), 64)
            self.assertEqual(snapshot['fixtures'], self.fixtures)

    def test_invalid_second_response_keeps_previous_snapshot(self):
        for fixtures in ([], [{'id': 1, 'team_h': 1, 'team_a': 99}], self.fixtures * 2):
            with self.subTest(fixtures=fixtures), TemporaryDirectory() as tmp:
                path = Path(tmp) / 'snapshot.json'
                path.write_text('previous')
                with self.assertRaises(ValueError):
                    refresh(path, self.session(fixtures))
                self.assertEqual(path.read_text(), 'previous')

    def test_http_failure_does_not_write_snapshot(self):
        session = self.session()
        session.get.side_effect = requests.ConnectionError('offline')
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'snapshot.json'
            with self.assertRaises(requests.ConnectionError):
                refresh(path, session)
            self.assertFalse(path.exists())

    def test_stale_cache_rejected(self):
        with TemporaryDirectory() as tmp, self.assertRaises(ValueError):
            refresh(Path(tmp) / 'snapshot.json', self.session(age='86401'))


if __name__ == '__main__':
    unittest.main()
