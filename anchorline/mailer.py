"""Mailbox: SMTP send, IMAP read (INBOX and the spam folder), plus an in-memory fake for tests."""
import email
import imaplib
import re
import smtplib
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parsedate_to_datetime

from . import config

SPAM_NAME_HINTS = ("[gmail]/spam", "spam", "junk", "junk e-mail", "junk email", "bulk mail")


def _body(msg):
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and not part.get_filename():
                return part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
        return ""
    return (msg.get_payload(decode=True) or b"").decode(msg.get_content_charset() or "utf-8", "replace")


def find_spam_folder(imap):
    """The server's junk folder: the one flagged \\Junk, else a well-known name. None if there is none."""
    typ, data = imap.list()
    names = []
    for raw in data or []:
        line = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
        m = re.match(r'\((?P<flags>[^)]*)\)\s+(?P<sep>"[^"]*"|NIL)\s+(?P<name>.+)$', line)
        if not m:
            continue
        name = m.group("name").strip().strip('"')
        if "\\junk" in m.group("flags").lower():
            return name
        names.append(name)
    for hint in SPAM_NAME_HINTS:
        for n in names:
            if n.lower() == hint:
                return n
    return None


class Mailbox:
    enabled = True

    def __init__(self, settings=None):
        self.s = settings or config.mail_settings()
        if not self.s["address"] or not self.s["password"]:
            raise RuntimeError("MAIL_ADDRESS / MAIL_PASSWORD not set")

    def verify(self):
        """Log in to SMTP and IMAP without sending or changing anything."""
        with smtplib.SMTP_SSL(self.s["smtp_host"], self.s["smtp_port"], timeout=30) as smtp:
            smtp.login(self.s["address"], self.s["password"])
        imap = imaplib.IMAP4_SSL(self.s["imap_host"], timeout=20)
        try:
            imap.login(self.s["address"], self.s["password"])
            imap.select("INBOX", readonly=True)
            return {"spam_folder": find_spam_folder(imap)}
        finally:
            imap.logout()

    def send(self, to, subject, body, html=None, in_reply_to=None, cc=None):
        m = EmailMessage()
        m["From"], m["To"], m["Subject"] = self.s["address"], to, subject
        if cc:                                  # one message with a Cc, never two sends: the report reads as one report
            m["Cc"] = cc
        m["Date"], m["Message-ID"] = formatdate(localtime=False), make_msgid(domain="anchorline.local")
        if in_reply_to:
            m["In-Reply-To"] = in_reply_to
        m.set_content(body)
        if html:
            m.add_alternative(html, subtype="html")
        with smtplib.SMTP_SSL(self.s["smtp_host"], self.s["smtp_port"], timeout=15) as smtp:
            smtp.login(self.s["address"], self.s["password"])
            smtp.send_message(m)
        return m["Message-ID"]

    def _read_folder(self, imap, folder, since_uid, label):
        out, last = [], since_uid
        typ, _ = imap.select('"' + folder.replace('"', "") + '"', readonly=True)
        if typ != "OK":
            return out, last
        typ, data = imap.uid("search", None, f"UID {since_uid + 1}:*")
        for uid in (data[0].split() if data and data[0] else []):
            u = int(uid)
            if u <= since_uid:
                continue
            typ, md = imap.uid("fetch", uid, "(BODY.PEEK[])")      # PEEK: never marks mail as read
            msg = email.message_from_bytes(md[0][1])
            try:
                when = parsedate_to_datetime(msg["Date"]).isoformat()
            except Exception:  # noqa: BLE001
                when = ""
            out.append({"message_id": msg["Message-ID"] or f"{label}-uid-{u}", "from": msg["From"] or "",
                        "to": msg["To"] or "", "subject": msg["Subject"] or "", "body": _body(msg),
                        "date": when, "auth": msg.get("Authentication-Results", ""), "folder": label})
            last = max(last, u)
        return out, last

    def fetch_new(self, state=None):
        """state: {'INBOX': last_uid, 'SPAM': last_uid}. Returns (messages, new_state). Read-only."""
        state = dict(state or {})
        out = []
        imap = imaplib.IMAP4_SSL(self.s["imap_host"], timeout=20)
        try:
            imap.login(self.s["address"], self.s["password"])
            msgs, state["INBOX"] = self._read_folder(imap, "INBOX", state.get("INBOX", 0), "INBOX")
            out += msgs
            spam = find_spam_folder(imap)
            if spam:
                msgs, state["SPAM"] = self._read_folder(imap, spam, state.get("SPAM", 0), "SPAM")
                out += msgs
        finally:
            try:
                imap.logout()
            except Exception:  # noqa: BLE001
                pass
        return out, state


class NoMailbox:
    """Stands in when MAIL_ADDRESS / MAIL_PASSWORD are not set. Trading does not depend on the mailbox:
    the scheduler skips the report and the mail poll (with a warning) and still scans and trades."""
    enabled = False

    def __init__(self, reason="MAIL_ADDRESS / MAIL_PASSWORD not set"):
        self.reason = reason

    def fetch_new(self, state):
        return [], state

    def send(self, *a, **k):
        raise RuntimeError("mailbox not configured: " + self.reason)

    def verify(self):
        raise RuntimeError("mailbox not configured: " + self.reason)


def open_mailbox():
    """The single entry point. Gmail API (OAuth refresh token) if all three GOOGLE_* are set, else SMTP/IMAP with an app
    password, else NoMailbox."""
    g = config.google_settings()
    if g["client_id"] and g["client_secret"] and g["refresh_token"]:
        from .gmailbox import GmailMailbox
        return GmailMailbox(g)
    s = config.mail_settings()
    if not s["address"] or not s["password"]:
        return NoMailbox()
    return Mailbox(s)


class FakeMailbox:
    enabled = True

    def __init__(self):
        self.outbox, self.inbox, self.n = [], [], 0

    def send(self, to, subject, body, html=None, in_reply_to=None, cc=None):
        self.n += 1
        mid = f"<fake-{self.n}@anchorline.local>"
        self.outbox.append({"to": to, "subject": subject, "body": body, "html": html, "message_id": mid, "cc": cc})
        return mid

    def deliver(self, from_header, subject, body, auth="", message_id=None, folder="INBOX"):
        self.n += 1
        self.inbox.append({"message_id": message_id or f"<in-{self.n}@test>", "from": from_header,
                           "to": "system", "subject": subject, "body": body, "date": "", "auth": auth,
                           "folder": folder})

    def fetch_new(self, state=None):
        seen = (state or {}).get("n", 0)
        return list(self.inbox[seen:]), {"n": len(self.inbox)}
