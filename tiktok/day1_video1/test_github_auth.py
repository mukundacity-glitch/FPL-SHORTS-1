"""Regression tests: token is restricted to the official GitHub API host."""
import os
import unittest
from unittest.mock import Mock,patch
from build_episode import github_api_get

class GitHubAuthTest(unittest.TestCase):
    def test_auth_and_redirect_guard(self):
        session=Mock()
        with patch.dict(os.environ,{"GH_TOKEN":"test-only-token"},clear=True):
            github_api_get(session,"https://api.github.com/repos/example/repo/commits/main",timeout=(10,45))
        self.assertEqual(session.get.call_args.kwargs["headers"]["Authorization"],"Bearer test-only-token")
        self.assertFalse(session.get.call_args.kwargs["allow_redirects"])
    def test_no_token_to_other_hosts(self):
        session=Mock()
        for url in ("https://raw.githubusercontent.com/example/repo/main/data.json","https://fantasy.premierleague.com/api/bootstrap-static/","https://api.github.com.evil.example/","http://api.github.com/"):
            with self.assertRaises(ValueError):github_api_get(session,url)
        session.get.assert_not_called()
    def test_tokenless_local_use(self):
        session=Mock()
        with patch.dict(os.environ,{},clear=True):
            github_api_get(session,"https://api.github.com/repos/example/repo")
        self.assertNotIn("Authorization",session.get.call_args.kwargs["headers"])
