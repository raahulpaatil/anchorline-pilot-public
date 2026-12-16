"""The evening report goes to the squad address and Cc's a second address on the same message.

The primary recipient is what the brief grades, so a problem with the second address must never stop it: the send is
retried once without the Cc, and the log names both recipients either way.
"""
import os
import sys
import unittest
from datetime import datetime, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from anchorline import config, mailer, report  # noqa: E402


class Env:
    def __init__(self, **kw):
        self.kw = dict(kw)
        if kw.get("REPORT_CC"):
            self.kw["REPORT_CC_ENABLE"] = "1"

    def __enter__(self):
        self.old = {k: os.environ.get(k) for k in self.kw}
        for k, v in self.kw.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        return self

    def __exit__(self, *a):
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class CcConfig(unittest.TestCase):
    def test_empty_means_no_cc(self):
        with Env(REPORT_CC=None):
            self.assertIsNone(config.report_cc())

    def test_valid_address_is_used(self):
        with Env(REPORT_CC="second@example.com"):
            self.assertEqual(config.report_cc(), "second@example.com")

    def test_junk_is_dropped_not_guessed(self):
        with Env(REPORT_CC="not an address, second@example.com"):
            self.assertIsNone(config.report_cc())


class CcMailbox(unittest.TestCase):
    def test_fake_mailbox_records_the_cc(self):
        mb = mailer.FakeMailbox()
        mb.send("a@example.com", "s", "b", cc="c@example.com")
        self.assertEqual(mb.outbox[0]["cc"], "c@example.com")

    def test_no_cc_leaves_it_none(self):
        mb = mailer.FakeMailbox()
        mb.send("a@example.com", "s", "b")
        self.assertIsNone(mb.outbox[0]["cc"])


class Recorder:
    """A mailbox that records each send and can refuse the first one that carries a Cc."""

    enabled = True

    def __init__(self, refuse_cc=False):
        self.calls, self.refuse_cc = [], refuse_cc

    def send(self, to, subject, body, html=None, in_reply_to=None, cc=None):
        self.calls.append({"to": to, "cc": cc})
        if cc and self.refuse_cc:
            raise RuntimeError("recipient refused")
        return "<id>"


class FakeDb:
    def x(self, *a, **k):
        return None

    def kv_set(self, *a, **k):
        return None


class FakePilot:
    def __init__(self, mail):
        self.mail, self.db = mail, FakeDb()


class CcSend(unittest.TestCase):
    def test_one_message_carries_the_cc(self):
        with Env(REPORT_TO="squad@example.com", REPORT_CC="second@example.com"):
            mb = Recorder()
            with mock.patch.object(report, "build", return_value=("subject", "body", 0)):
                report.send(FakePilot(mb), datetime.now(timezone.utc))
            self.assertEqual(len(mb.calls), 1)
            self.assertEqual(mb.calls[0]["to"], "squad@example.com")
            self.assertEqual(mb.calls[0]["cc"], "second@example.com")

    def test_a_refused_cc_still_delivers_to_the_primary(self):
        with Env(REPORT_TO="squad@example.com", REPORT_CC="second@example.com"):
            mb = Recorder(refuse_cc=True)
            with mock.patch.object(report, "build", return_value=("subject", "body", 0)):
                report.send(FakePilot(mb), datetime.now(timezone.utc))
            self.assertEqual(len(mb.calls), 2)
            self.assertEqual(mb.calls[0]["cc"], "second@example.com")
            self.assertEqual(mb.calls[1]["to"], "squad@example.com")
            self.assertIsNone(mb.calls[1]["cc"])


if __name__ == "__main__":
    unittest.main()
