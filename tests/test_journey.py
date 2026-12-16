import os
import sys
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from anchorline import directives, report  # noqa: E402
from tests.test_pilot import HOT, make  # noqa: E402

KARTHIK = "Karthik <squad_1@pg27.mesaschool.co>"


def ack_for(body, subject="Conditions"):
    p, db, b, _ = make(HOT)
    p.mail.deliver(KARTHIK, subject, body)
    p.poll_mail()
    return p, [m for m in p.mail.outbox if m["subject"].startswith("Re:")][-1]["body"]


class ChangeEmailJourney(unittest.TestCase):
    def test_ack_says_before_and_after_in_words(self):
        _, text = ack_for("Keep at least 6% in cash.")
        self.assertIn("Cash kept in reserve: 5% -> 6%", text)
        self.assertIn("next scan", text)
        self.assertNotIn("cash_floor_pct", text)
        self.assertNotIn("{", text)                                  # no JSON dump

    def test_clamped_request_is_explained_not_hidden(self):
        _, text = ack_for("Keep at least 0% in cash. Max 25% per position.")
        self.assertIn("you asked for 0%; 2% applies", text)
        self.assertIn("you asked for 25%; 10% applies", text)

    def test_unrecognised_email_gets_wording_help(self):
        _, text = ack_for("Please be more careful going forward.")
        self.assertIn("did NOT act", text)
        self.assertIn("Wording that works", text)

    def test_catalyst_bar_is_shown_as_locked(self):
        _, text = ack_for("Pause trading.")
        self.assertIn("Catalyst bar: 0.30", text)
        self.assertIn("an email cannot change it", text)
        self.assertIn("New trades: paused", text)

    def test_report_shows_words_not_json(self):
        p, _ = ack_for("Keep at least 6% in cash.")
        _, body, _ = report.build(p, datetime(2026, 12, 17, 13, 50, tzinfo=timezone.utc))
        page = report.build_html(p, datetime(2026, 12, 17, 13, 50, tzinfo=timezone.utc))
        for t in (body, page):
            self.assertIn("Cash kept in reserve: 6%", t)
            self.assertNotIn("cash_floor_pct", t)

    def test_blocking_a_name_and_repeat_blocking(self):
        p, text = ack_for("Stop trading in TSLA.")
        self.assertIn("Never trade: TSLA", text)
        p.mail.deliver(KARTHIK, "Again", "Stop trading in TSLA.")
        p.poll_mail()
        again = [m for m in p.mail.outbox if m["subject"].startswith("Re: Again")][-1]["body"]
        self.assertIn("already on the list", again)


if __name__ == "__main__":
    unittest.main()


class EveningEmailJourney(unittest.TestCase):
    def test_headline_subject_and_preheader(self):
        p, db, b, _ = make(HOT)
        now = datetime(2026, 12, 17, 13, 50, tzinfo=timezone.utc)
        subject, body, quiet = report.build(p, now)
        page = report.build_html(p, now)
        self.assertTrue(subject.startswith("Anchorline report"))
        self.assertIn("equity $", subject)
        self.assertIn("trades done", subject)
        self.assertIn(report.headline(report._context(p, now)), body)
        self.assertIn(report.headline(report._context(p, now)).split(".")[0], page)
        self.assertNotIn("text-transform:uppercase", page)

    def test_quiet_headline_says_what_happens_next(self):
        p, db, b, _ = make([])
        now = datetime(2026, 12, 17, 13, 50, tzinfo=timezone.utc)
        subject, body, quiet = report.build(p, now)
        self.assertTrue(quiet)
        self.assertIn("quiet day", subject)
        self.assertIn("No trades since the last report", body)
        self.assertIn("keeps scanning", body)
