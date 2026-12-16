import base64
import json
import os
import sys
import unittest
import urllib.parse
from email import message_from_bytes

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from anchorline import config, directives, mailer  # noqa: E402
from anchorline.gmailbox import GmailMailbox, MailError  # noqa: E402

SETTINGS = {"client_id": "cid", "client_secret": "csecret", "refresh_token": "rtoken"}


def b64(s):
    return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")


def gmsg(mid, frm, subject, body, ts, labels=("INBOX",), headers=None, html_only=False):
    hdr = [{"name": "From", "value": frm}, {"name": "To", "value": "pilot@example.org"},
           {"name": "Subject", "value": subject}, {"name": "Message-ID", "value": f"<{mid}@mail>"},
           {"name": "Date", "value": "Wed, 16 Dec 2026 09:00:00 +0000"}] + (headers or [])
    part = {"mimeType": "text/html" if html_only else "text/plain", "filename": "", "body": {"data": b64(body)}}
    payload = {"headers": hdr, "mimeType": "multipart/alternative", "parts": [
        {"mimeType": "text/plain", "filename": "x.txt", "body": {"data": b64("ATTACHMENT")}}, part]}
    return {"id": mid, "labelIds": list(labels), "internalDate": str(ts * 1000), "payload": payload}


class FakeGoogle:
    """Stands in for oauth2.googleapis.com and gmail.googleapis.com."""
    def __init__(self):
        self.calls, self.messages, self.sent, self.token_n = [], {}, [], 0
        self.fail_token = None
        self.expire_next_api_call = False

    def __call__(self, method, url, headers, body, timeout=20):
        self.calls.append((method, url.split("?")[0]))
        u = urllib.parse.urlparse(url)
        q = urllib.parse.parse_qs(u.query)
        if u.netloc == "oauth2.googleapis.com":
            form = urllib.parse.parse_qs(body.decode())
            assert form["grant_type"] == ["refresh_token"] and form["refresh_token"] == ["rtoken"]
            if self.fail_token:
                return 400, json.dumps({"error": self.fail_token}).encode()
            self.token_n += 1
            return 200, json.dumps({"access_token": f"at{self.token_n}", "expires_in": 3600}).encode()
        if self.expire_next_api_call:
            self.expire_next_api_call = False
            return 401, b"{}"
        assert headers["Authorization"].startswith("Bearer at")
        path = u.path.replace("/gmail/v1/users/me", "")
        if path == "/profile":
            return 200, json.dumps({"emailAddress": "pilot@example.org"}).encode()
        if path == "/messages/send":
            self.sent.append(json.loads(body)["raw"])
            return 200, b'{"id":"sent1"}'
        if path == "/messages":
            assert q["includeSpamTrash"] == ["true"]
            after = int(q["q"][0].split("after:")[1].split()[0])
            hits = sorted((m for m in self.messages.values() if int(m["internalDate"]) // 1000 >= after),
                          key=lambda m: -int(m["internalDate"]))
            return 200, json.dumps({"messages": [{"id": m["id"]} for m in hits]}).encode()
        if path.startswith("/messages/"):
            assert q["format"] == ["full"]
            return 200, json.dumps(self.messages[path.rsplit("/", 1)[1]]).encode()
        return 404, b"{}"


def box(g=None):
    g = g or FakeGoogle()
    return GmailMailbox(SETTINGS, http=g, clock=lambda: 1_800_000_000), g


class Transport(unittest.TestCase):
    def test_token_refresh_is_cached_and_repeated_after_a_401(self):
        b, g = box()
        b.verify(); b.verify()
        self.assertEqual(g.token_n, 1)                         # one refresh serves both calls
        g.expire_next_api_call = True
        b._addr = None
        b.address()
        self.assertEqual(g.token_n, 2)                         # a 401 forces exactly one more refresh, then succeeds

    def test_dead_refresh_token_is_explained_without_leaking_secrets(self):
        b, g = box(); g.fail_token = "invalid_grant"
        with self.assertRaises(MailError) as cm:
            b.verify()
        msg = str(cm.exception)
        self.assertIn("invalid_grant", msg); self.assertIn("7 days", msg)
        for secret in ("rtoken", "csecret", "cid"):
            self.assertNotIn(secret, msg)
        for secret in ("rtoken", "csecret"):
            self.assertNotIn(secret, repr(b))

    def test_send_builds_a_real_rfc2822_message(self):
        b, g = box()
        mid = b.send("squad_1@pg27.mesaschool.co", "Report", "hello body", in_reply_to="<x@y>")
        m = message_from_bytes(base64.urlsafe_b64decode(g.sent[0]))
        self.assertEqual(m["To"], "squad_1@pg27.mesaschool.co")
        self.assertEqual(m["From"], "pilot@example.org")        # the authorised account, from the profile
        self.assertEqual(m["Subject"], "Report"); self.assertEqual(m["In-Reply-To"], "<x@y>")
        self.assertEqual(m["Message-ID"], mid)
        self.assertIn("hello body", m.get_payload(decode=True).decode())

    def test_list_and_get_decode_like_the_imap_reader(self):
        b, g = box()
        g.messages["a1"] = gmsg("a1", "Karthik <squad_1@pg27.mesaschool.co>", "Conditions", "Keep at least 6% cash.",
                                1_799_999_000, headers=[{"name": "Authentication-Results", "value": "mx; dkim=pass; spf=pass"}])
        g.messages["s1"] = gmsg("s1", "squad_1@pg27.mesaschool.co", "In spam", "Pause trading.", 1_799_999_500,
                                labels=("SPAM",), headers=[{"name": "Received-SPF", "value": "fail (domain does not designate)"}])
        msgs, st = b.fetch_new({})
        self.assertEqual([m["message_id"] for m in msgs], ["<a1@mail>", "<s1@mail>"])       # oldest first
        a, s = msgs
        self.assertEqual(set(a), {"message_id", "from", "to", "subject", "body", "date", "auth", "folder"})
        self.assertEqual((a["body"], a["folder"]), ("Keep at least 6% cash.", "INBOX"))      # attachment part skipped
        self.assertEqual(s["folder"], "SPAM")
        self.assertIn("dkim=pass", a["auth"]); self.assertIn("spf=fail", s["auth"])           # Received-SPF surfaced
        self.assertTrue(a["date"].startswith("2026-12-16"))

    def test_nothing_is_processed_twice(self):
        b, g = box()
        g.messages["a1"] = gmsg("a1", "x@y.z", "hi", "one", 1_799_999_000)
        first, st = b.fetch_new({})
        again, st2 = b.fetch_new(st)
        self.assertEqual((len(first), len(again)), (1, 0))
        gets = [c for c in g.calls if c[1].endswith("/messages/a1")]
        self.assertEqual(len(gets), 1)                          # not even re-fetched
        g.messages["b2"] = gmsg("b2", "x@y.z", "hi2", "two", 1_800_000_050)
        new, st3 = b.fetch_new(st2)
        self.assertEqual([m["message_id"] for m in new], ["<b2@mail>"])
        replay, _ = b.fetch_new({})                             # lost state: the engine's message_id check is the backstop
        self.assertEqual(len(replay), 2)

    def test_engine_never_applies_a_replayed_directive_twice(self):
        from datetime import datetime, timezone
        from anchorline.broker import FakeBroker
        from anchorline.db import DB
        from anchorline.engine import Pilot
        b, g = box()
        g.messages["a1"] = gmsg("a1", "squad_1@pg27.mesaschool.co", "c", "Keep at least 6% cash.", 1_799_999_000)
        db = DB(":memory:")
        p = Pilot(db, FakeBroker(), None, b)
        p.poll_mail(); db.kv_set("imap_state", {})              # simulate lost state
        p.poll_mail()
        self.assertEqual(db.one("SELECT COUNT(*) c FROM directives")["c"], 1)
        self.assertEqual(db.one("SELECT COUNT(*) c FROM emails WHERE direction='in'")["c"], 1)

    def test_trusted_sender_rule_is_unchanged_and_honest_about_authentication(self):
        ok, why = directives.sender_is_karthik("Karthik <squad_1@pg27.mesaschool.co>", "mx; dkim=pass; spf=pass")
        self.assertTrue(ok); self.assertIn("dkim=pass", why)
        ok, why = directives.sender_is_karthik("squad_1@pg27.mesaschool.co", "")
        self.assertTrue(ok); self.assertIn("no authentication verdict", why)          # no invented pass
        self.assertFalse(directives.sender_is_karthik("squad_1@pg27.mesaschool.co", "spf=fail")[0])
        self.assertFalse(directives.sender_is_karthik("\"squad_1@pg27.mesaschool.co\" <evil@x.com>")[0])
        self.assertFalse(directives.sender_is_karthik("squad_1@pg27.mesaschool.co.evil.com")[0])


class Selection(unittest.TestCase):
    KEYS = ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN", "MAIL_ADDRESS", "MAIL_PASSWORD"]

    def setUp(self):
        self.saved = {k: os.environ.pop(k, None) for k in self.KEYS}

    def tearDown(self):
        for k, v in self.saved.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    def set(self, **kw):
        for k, v in kw.items():
            os.environ[k] = v

    def test_nothing_set_is_no_mailbox(self):
        self.assertFalse(mailer.open_mailbox().enabled)

    def test_app_password_only_is_smtp_imap(self):
        self.set(MAIL_ADDRESS="a@b.c", MAIL_PASSWORD="abcd efgh ijkl mnop")
        self.assertIsInstance(mailer.open_mailbox(), mailer.Mailbox)

    def test_all_three_google_values_use_the_gmail_api_even_if_app_password_is_set(self):
        self.set(MAIL_ADDRESS="a@b.c", MAIL_PASSWORD="pw", GOOGLE_CLIENT_ID="i", GOOGLE_CLIENT_SECRET="s",
                 GOOGLE_REFRESH_TOKEN="r")
        self.assertIsInstance(mailer.open_mailbox(), GmailMailbox)

    def test_two_of_three_google_values_fall_back(self):
        self.set(GOOGLE_CLIENT_ID="i", GOOGLE_CLIENT_SECRET="s")
        self.assertIsInstance(mailer.open_mailbox(), mailer.NoMailbox)
        self.set(MAIL_ADDRESS="a@b.c", MAIL_PASSWORD="pw")
        self.assertIsInstance(mailer.open_mailbox(), mailer.Mailbox)

    def test_blank_or_whitespace_google_values_count_as_unset(self):
        self.set(GOOGLE_CLIENT_ID="i", GOOGLE_CLIENT_SECRET="s", GOOGLE_REFRESH_TOKEN="  \n")
        self.assertIsInstance(mailer.open_mailbox(), mailer.NoMailbox)

    def test_report_still_goes_only_to_report_to(self):
        os.environ.pop("REPORT_TO", None)
        self.assertEqual(config.report_to(), "squad_1@pg27.mesaschool.co")


if __name__ == "__main__":
    unittest.main()
