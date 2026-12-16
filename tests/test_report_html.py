import os
import sys
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from anchorline import report, scheduler  # noqa: E402
from tests.test_pilot import HOT, make  # noqa: E402

UTC = timezone.utc
WHEN = datetime(2026, 12, 17, 13, 50, tzinfo=UTC)


class HtmlReport(unittest.TestCase):
    def test_active_day_is_a_full_html_page_with_the_facts(self):
        p, db, b, _ = make(HOT)
        scheduler.tick(p, datetime(2026, 12, 16, 15, 5, tzinfo=UTC))
        b.prices["AAA"] = 51.5
        scheduler.tick(p, datetime(2026, 12, 16, 15, 20, tzinfo=UTC))
        page = report.build_html(p, WHEN)
        self.assertTrue(page.startswith("<!doctype html>"))
        for needle in ("Pilot report", "AAA", "+$210.00", "https://example.com/a", "1 / 20", "Catalyst bar", "0.30"):
            self.assertIn(needle, page)
        self.assertNotIn("<script", page.lower())
        self.assertNotIn("$+", page)                               # signs read +$210.00, never $+210.00

    def test_quiet_day_says_why(self):
        p, db, b, _ = make({})
        page = report.build_html(p, WHEN)
        self.assertIn("nothing was done", page.lower())
        self.assertIn("0 / 20", page)

    def test_untrusted_text_is_escaped_and_only_http_links_are_clickable(self):
        p, db, b, _ = make(HOT)
        scheduler.tick(p, datetime(2026, 12, 16, 15, 5, tzinfo=UTC))
        db.x("UPDATE trades SET news_title=?, news_url=?", ('<img src=x onerror=alert(1)> & "co"', "javascript:alert(1)"))
        page = report.build_html(p, WHEN)
        self.assertNotIn("<img src=x", page)
        self.assertIn("&lt;img src=x", page)
        self.assertNotIn('href="javascript:', page)

    def test_send_attaches_the_html_and_survives_a_layout_failure(self):
        p, db, b, _ = make(HOT)
        scheduler.tick(p, datetime(2026, 12, 16, 15, 5, tzinfo=UTC))
        report.send(p, WHEN)
        sent = [m for m in p.mail.outbox if m["subject"].startswith("Anchorline report")][-1]
        self.assertTrue(sent["html"].startswith("<!doctype html>"))
        self.assertIn("Anchorline pilot report", sent["body"])      # the plain-text part is still there
        orig = report.build_html
        report.build_html = lambda *a, **k: 1 / 0
        try:
            p.db.kv_set("last_report_at", "1970-01-01T00:00:00+00:00")
            report.send(p, WHEN)
        finally:
            report.build_html = orig
        again = [m for m in p.mail.outbox if m["subject"].startswith("Anchorline report")][-1]
        self.assertIsNone(again["html"])                             # fell back to plain text, report still went out


if __name__ == "__main__":
    unittest.main()
