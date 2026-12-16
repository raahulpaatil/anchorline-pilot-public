"""Mail over the Gmail API with an OAuth refresh token (stdlib only). Same surface as mailer.Mailbox:
enabled, verify(), send(), fetch_new(state). Used when GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET and GOOGLE_REFRESH_TOKEN
are all set; selection lives in mailer.open_mailbox().

Scopes the refresh token needs: https://www.googleapis.com/auth/gmail.send and gmail.readonly (reading never marks mail read).
Nothing here prints or stores a token, a secret or a message body.
"""
import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parsedate_to_datetime

from . import config

TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://gmail.googleapis.com/gmail/v1/users/me"
FIRST_LOOKBACK_S = 7 * 86400      # first poll: look back a week (directives older than the pilot are irrelevant)
OVERLAP_S = 120                   # re-ask a little before the newest message seen; `seen` ids stop any re-processing
MAX_FETCH = 40                    # messages read per poll; the rest wait for the next tick
SEEN_KEEP = 300


class MailError(Exception):
    pass


def urllib_http(method, url, headers, body, timeout=20):
    """The real HTTP layer. Tests replace it with a fake taking the same arguments."""
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=config.ssl_context()) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except urllib.error.URLError as e:
        raise MailError(f"network error: {e.reason}")


def _b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class GmailMailbox:
    enabled = True

    def __init__(self, settings=None, http=None, clock=time.time):
        self.g = settings or config.google_settings()
        if not (self.g["client_id"] and self.g["client_secret"] and self.g["refresh_token"]):
            raise RuntimeError("GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET / GOOGLE_REFRESH_TOKEN not all set")
        self.http, self.clock = http or urllib_http, clock
        self._token, self._exp, self._addr = None, 0, None
        self.token_refreshes = 0

    def __repr__(self):                      # never expose credentials
        return "GmailMailbox()"

    # ---------- auth ----------
    def _access_token(self, force=False):
        if self._token and not force and self.clock() < self._exp - 60:
            return self._token
        body = urllib.parse.urlencode({
            "client_id": self.g["client_id"], "client_secret": self.g["client_secret"],
            "refresh_token": self.g["refresh_token"], "grant_type": "refresh_token"}).encode()
        st, raw = self.http("POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"}, body)
        try:
            j = json.loads(raw or b"{}")
        except ValueError:
            j = {}
        if st != 200 or "access_token" not in j:
            code = j.get("error", f"HTTP {st}")
            hint = (" The refresh token is expired or revoked (a token on a consent screen in Testing mode lasts 7 days): "
                    "make a new one." if code == "invalid_grant" else "")
            raise MailError(f"Google token refresh failed: {code}.{hint}")
        self.token_refreshes += 1
        self._token, self._exp = j["access_token"], self.clock() + int(j.get("expires_in", 3600))
        return self._token

    def _call(self, method, path, body=None, query=None):
        url = API + path + ("?" + urllib.parse.urlencode(query, doseq=True) if query else "")
        for attempt in (0, 1):
            h = {"Authorization": f"Bearer {self._access_token(force=attempt == 1)}"}
            if body is not None:
                h["Content-Type"] = "application/json"
            st, raw = self.http(method, url, h, json.dumps(body).encode() if body is not None else None)
            if st == 401 and attempt == 0:
                continue                      # access token expired early: refresh once and retry
            break
        if st == 403:
            raise MailError("Gmail API refused the call (HTTP 403): the token lacks the gmail.send / gmail.readonly "
                            "scope, or the Gmail API is not enabled in the Google Cloud project")
        if st != 200:
            raise MailError(f"Gmail API {method} {path.split('?')[0]}: HTTP {st}")
        return json.loads(raw or b"{}")

    # ---------- surface shared with mailer.Mailbox ----------
    def address(self):
        if not self._addr:
            self._addr = self._call("GET", "/profile")["emailAddress"]
        return self._addr

    def verify(self):
        """Refresh a token and read the profile. Sends nothing, changes nothing."""
        return {"spam_folder": "SPAM (Gmail label, read through includeSpamTrash)", "address": self.address()}

    def send(self, to, subject, body, html=None, in_reply_to=None, cc=None):
        m = EmailMessage()
        m["From"], m["To"], m["Subject"] = self.address(), to, subject
        if cc:                                  # one message with a Cc, never two sends: the report reads as one report
            m["Cc"] = cc
        m["Date"], m["Message-ID"] = formatdate(localtime=False), make_msgid(domain="anchorline.local")
        if in_reply_to:
            m["In-Reply-To"] = in_reply_to
        m.set_content(body)
        if html:
            m.add_alternative(html, subtype="html")
        raw = base64.urlsafe_b64encode(m.as_bytes()).decode()
        self._call("POST", "/messages/send", {"raw": raw})
        return m["Message-ID"]

    def fetch_new(self, state=None):
        """state: {'after': epoch_s, 'seen': [gmail ids]}. Returns (messages, new_state). Read-only; a message already in
        `seen` is never fetched again, and the engine also drops any message_id it has stored, so nothing is processed twice."""
        state = dict(state or {})
        after = int(state.get("after") or (self.clock() - FIRST_LOOKBACK_S))
        seen = list(state.get("seen") or [])
        ids, page = [], None
        for _ in range(3):
            q = {"q": f"after:{after} -in:sent -in:drafts -in:trash", "includeSpamTrash": "true", "maxResults": "100"}
            if page:
                q["pageToken"] = page
            j = self._call("GET", "/messages", query=q)
            ids += [m["id"] for m in j.get("messages", [])]
            page = j.get("nextPageToken")
            if not page:
                break
        fresh = [i for i in ids if i not in seen][::-1][:MAX_FETCH]          # oldest first
        out, newest = [], after
        for mid in fresh:
            j = self._call("GET", f"/messages/{mid}", query={"format": "full"})
            msg = self._to_message(j)
            out.append(msg)
            seen.append(mid)
            newest = max(newest, int(j.get("internalDate", "0")) // 1000)
        return out, {"after": max(newest - OVERLAP_S, 0) if fresh else after, "seen": seen[-SEEN_KEEP:]}

    # ---------- message decoding (same keys the IMAP reader produces) ----------
    @staticmethod
    def _headers(payload):
        out = {}
        for h in payload.get("headers", []):
            out.setdefault(h["name"].lower(), []).append(h["value"])
        return out

    @staticmethod
    def _text(part):
        """First text/plain part that is not an attachment, like mailer._body."""
        if part.get("mimeType") == "text/plain" and not part.get("filename") and part.get("body", {}).get("data"):
            return _b64d(part["body"]["data"]).decode("utf-8", "replace")
        for sub in part.get("parts", []) or []:
            t = GmailMailbox._text(sub)
            if t:
                return t
        return ""

    def _to_message(self, j):
        p = j.get("payload", {})
        h = self._headers(p)
        first = lambda k: (h.get(k) or [""])[0]
        try:
            when = parsedate_to_datetime(first("date")).isoformat()
        except Exception:  # noqa: BLE001
            when = datetime.fromtimestamp(int(j.get("internalDate", "0")) / 1000, timezone.utc).isoformat()
        auth = " ".join(h.get("authentication-results", []))
        spf = first("received-spf").strip().lower()
        for word in ("softfail", "fail", "pass", "neutral", "none"):          # surface Received-SPF as an spf= token
            if spf.startswith(word):
                auth += f" spf={word}"
                break
        return {"message_id": first("message-id") or f"gmail-{j['id']}", "from": first("from"), "to": first("to"),
                "subject": first("subject"), "body": self._text(p), "date": when, "auth": auth.strip(),
                "folder": "SPAM" if "SPAM" in j.get("labelIds", []) else "INBOX"}
