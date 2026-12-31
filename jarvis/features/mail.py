"""Gmail over IMAP with an app password (free, no card). Reads and saves drafts; it cannot send or delete."""
import email
import email.policy
import email.utils
import html
import imaplib
import os
import re
import time

from ..bridge import OTP_CONTEXT
from ..results import Result

SETUP = "Gmail isn't set up. Add GMAIL_ADDRESS and GMAIL_APP_PASSWORD in Settings (Google account > Security > App passwords)"


def body_text(message):
    part = message.get_body(preferencelist=("plain", "html"))
    text = part.get_content() if part else ""
    if part and part.get_content_subtype() == "html":
        text = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<(style|script).*?</\1>", "", text, flags=re.S | re.I)))
    return re.sub(r"\s+", " ", text).strip()


def find_code(subject, body):
    text = f"{subject} {body}"
    near = re.search(r"(?:otp|code|passcode|pin)\D{0,40}?(?<!\d)(\d{4,8})(?!\d)", text, re.I) or \
        re.search(r"(?<!\d)(\d{4,8})(?!\d)\D{0,40}?(?:is your|verification|otp)", text, re.I)
    return near[1] if near else None


class Mail:
    def _imap(self):
        address, password = os.environ.get("GMAIL_ADDRESS"), os.environ.get("GMAIL_APP_PASSWORD")
        if not address or not password:
            raise LookupError(SETUP)
        box = imaplib.IMAP4_SSL("imap.gmail.com", timeout=20)
        box.login(address, password.replace(" ", ""))
        return box

    def fetch_mail(self, search, limit=10):
        """Newest first, with Gmail search syntax. Opens the mailbox read-only, so nothing is marked read."""
        box = self._imap()
        try:
            box.select("INBOX", readonly=True)
            box.literal = search.encode()
            _, data = box.search("CHARSET", "UTF-8", "X-GM-RAW")
            out = []
            for number in reversed(data[0].split()[-limit:]):
                _, parts = box.fetch(number, "(BODY.PEEK[]<0.200000>)")
                m = email.message_from_bytes(parts[0][1], policy=email.policy.default)
                try:
                    text = body_text(m)
                except (LookupError, ValueError, KeyError):
                    text = ""
                out.append({"from": str(m["From"] or ""), "subject": str(m["Subject"] or ""), "date": str(m["Date"] or "")[:16],
                            "id": str(m["Message-ID"] or ""), "body": text[:3000]})
            return out
        finally:
            box.logout()

    def _mail(self, search, limit=10):
        try:
            return self.fetch_mail(search, limit), None
        except LookupError as e:
            return [], Result(False, str(e))
        except (OSError, imaplib.IMAP4.error) as e:
            return [], Result(False, f"Gmail didn't respond: {str(e)[:80]}")

    def do_mail_triage(self):
        messages, problem = self._mail("is:unread newer_than:7d category:primary", 15)
        if problem or not messages:
            return problem or Result(True, "No unread mail this week")
        safe = [m for m in messages if not OTP_CONTEXT.search(m["subject"] + " " + m["body"])]
        held = len(messages) - len(safe)
        listing = "\n".join(f"From: {m['from']}\nSubject: {m['subject']}\n{m['body'][:300]}\n" for m in safe)
        answer = self.llm("Triage these unread emails into: needs reply, worth reading, ignore. One line each.", listing) if safe else ""
        if held:
            answer += f"\n{held} with one-time codes kept on this PC."
        return self.text_panel(f"{len(messages)} unread", answer, f"{len(messages)} unread emails")

    def do_mail_search(self, query):
        messages, problem = self._mail(query, 10)
        if problem or not messages:
            return problem or Result(True, f"No mail matching {query}")
        lines = [html.escape(f"{m['date']}  {m['from'].split('<')[0].strip()}: {m['subject'][:70]}") for m in messages]
        return Result(True, f"{len(messages)} emails found", panel=("Mail search", lines))

    def do_mail_code(self, sender=""):
        """Stays on this PC: nothing here touches a model, the log or the history file."""
        messages, problem = self._mail(f"newer_than:2d {sender} (otp OR code OR verification OR passcode)", 6)
        if problem:
            return problem
        for m in messages:
            if code := find_code(m["subject"], m["body"]):
                self.clipboard(code)
                who = m["from"].split("<")[0].strip()
                return Result(True, f"Code from {who[:30]} copied", panel=("One-time code", [f"<b>{code}</b>", html.escape(f"{who}, {m['date']}")]))
        return Result(False, "No recent code found in your mail")

    def do_mail_draft(self, to, gist):
        messages, problem = self._mail(f"from:{to}", 1)
        if problem or not messages:
            return problem or Result(False, f"No email from {to}")
        m = messages[0]
        if OTP_CONTEXT.search(m["subject"] + " " + m["body"]):
            return Result(False, "That email holds a one-time code, so I won't send it to a model")
        text = self.llm("Write the body of an email reply saying what the user wants. Only the body, no subject line.",
                        f"They wrote:\nSubject: {m['subject']}\n{m['body'][:2000]}\n\nThe user wants to say: {gist}")
        self.check()
        reply = email.message.EmailMessage()
        reply["From"], reply["To"] = os.environ["GMAIL_ADDRESS"], m["from"]
        reply["Subject"] = m["subject"] if m["subject"].lower().startswith("re:") else f"Re: {m['subject']}"
        if m["id"]:
            reply["In-Reply-To"] = reply["References"] = m["id"]
        reply.set_content(text)
        box = self._imap()
        try:
            status, _ = box.append('"[Gmail]/Drafts"', "\\Draft", imaplib.Time2Internaldate(time.time()), reply.as_bytes())
        finally:
            box.logout()
        if status != "OK":
            return Result(False, "Gmail didn't save the draft")
        return Result(True, "Draft saved in Gmail. I haven't sent it",
                      panel=(f"Draft to {m['from'].split('<')[0].strip()}", [html.escape(line) for line in text.splitlines()]))
