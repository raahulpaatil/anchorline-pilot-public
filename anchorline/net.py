"""HTTP fetching, feed parsing and the openable-link check."""
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

from . import config


BUDGET_MSG = "time budget used up"       # status 0 with this body means "not tried", never "the page is broken"


class Http:
    def __init__(self, budget=None):
        self.calls = 0
        self.budget = budget           # optional budget.Budget: no request starts or waits past the call's deadline

    def get(self, url, timeout=20, max_bytes=400_000):
        """Returns (status, final_url, content_type, text). status 0 on network failure."""
        if self.budget is not None:
            left = self.budget.left()
            if left < 1.5:
                return (0, url, "", BUDGET_MSG)
            timeout = min(timeout, left - 0.5)
        self.calls += 1
        req = urllib.request.Request(url, headers={
            "User-Agent": config.USER_AGENT, "Accept": "text/html,application/xml,*/*"})
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=config.ssl_context()) as r:
                raw = r.read(max_bytes)
                return (r.status, r.geturl(), r.headers.get("Content-Type", ""),
                        raw.decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            return (e.code, url, "", "")
        except Exception as e:  # noqa: BLE001 - any network failure is "unreachable"
            return (0, url, "", str(e))


def _strip(tag):
    return tag.split("}", 1)[-1]


def _text(el, *names):
    for ch in el:
        if _strip(ch.tag) in names and (ch.text or "").strip():
            return ch.text.strip()
    return ""


def _parse_dt(s):
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def parse_feed(xml_text):
    """RSS 2.0 or Atom -> list of dicts(title, url, published(datetime|None), summary)."""
    try:
        root = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    except ET.ParseError:
        return []
    out = []
    for el in root.iter():
        t = _strip(el.tag)
        if t not in ("item", "entry"):
            continue
        link = _text(el, "link")
        if not link:
            for ch in el:
                if _strip(ch.tag) == "link" and ch.get("href"):
                    link = ch.get("href")
                    break
        out.append({
            "title": re.sub(r"\s+", " ", _text(el, "title")),
            "url": link,
            "published": _parse_dt(_text(el, "pubDate", "published", "updated", "date")),
            "summary": re.sub(r"<[^>]+>", " ", _text(el, "description", "summary", "content")),
        })
    return out


PAYWALL_MARKERS = ("subscribe to continue", "subscription required", "sign in to read",
                   "subscribe to read", "to continue reading", "create a free account to read",
                   "this content is for subscribers")
PAYWALL_HOSTS = ("wsj.com", "ft.com", "bloomberg.com", "barrons.com", "economist.com",
                 "nytimes.com", "businessinsider.com", "seekingalpha.com")


def verify_link(http, url):
    """True only if the article opens logged-out: 200, html, not a known paywall."""
    if not url or not url.startswith("http"):
        return False, "no url"
    host = (urlparse(url).hostname or "").lower()
    if any(host == h or host.endswith("." + h) for h in PAYWALL_HOSTS):
        return False, f"paywalled host {host}"
    status, final, ctype, body = http.get(url, max_bytes=120_000)
    if status == 0 and body == BUDGET_MSG:
        return False, BUDGET_MSG
    if status != 200:
        return False, f"HTTP {status}"
    fhost = (urlparse(final).hostname or "").lower()
    if any(fhost == h or fhost.endswith("." + h) for h in PAYWALL_HOSTS):
        return False, f"redirected to paywalled host {fhost}"
    if "html" not in ctype.lower() and "xml" not in ctype.lower():
        return False, f"unexpected content-type {ctype!r}"
    low = body.lower()
    if len(low) < 1500:
        return False, "page body too short"
    for m in PAYWALL_MARKERS:
        if m in low:
            return False, f"paywall marker: {m}"
    return True, "opens logged out (HTTP 200)"
