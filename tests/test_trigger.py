"""The Vercel schedule function asks GitHub to run the tick workflow. It never logs or returns the token."""
import json
import os
import sys
import unittest
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from api import trigger  # noqa: E402


class FakeResp:
    def __init__(self, status, body=b""):
        self.status, self.body = status, body

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Dispatch(unittest.TestCase):
    def test_queued(self):
        seen = {}

        def opener(req, timeout=15):
            seen["url"] = req.full_url
            seen["auth"] = req.get_header("Authorization")
            seen["body"] = json.loads(req.data)
            return FakeResp(204)

        status, body = trigger.dispatch("tok", opener=opener)
        self.assertEqual(status, 204)
        self.assertEqual(seen["url"],
                         "https://api.github.com/repos/raahulpaatil/anchorline-pilot-public/actions/workflows/tick.yml/dispatches")
        self.assertEqual(seen["auth"], "Bearer tok")
        self.assertEqual(seen["body"], {"ref": "main"})

    def test_github_refusal_is_reported_not_raised(self):
        def opener(req, timeout=15):
            raise urllib.error.HTTPError(req.full_url, 401, "Bad credentials", {}, None)

        status, body = trigger.dispatch("bad", opener=opener)
        self.assertEqual(status, 401)

    def test_network_failure_is_reported_not_raised(self):
        def opener(req, timeout=15):
            raise urllib.error.URLError("no route")

        status, body = trigger.dispatch("tok", opener=opener)
        self.assertEqual(status, 0)

    def test_missing_token_env_is_named(self):
        self.assertEqual(trigger.TOKEN_ENV, "GITHUB_DISPATCH_TOKEN")


if __name__ == "__main__":
    unittest.main()
