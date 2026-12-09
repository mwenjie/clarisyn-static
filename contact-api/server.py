"""Same-origin contact endpoint for the Clarisyn static website (stdlib only)."""
import json
import os
import re
import smtplib
import ssl
import threading
import time
from collections import OrderedDict, deque
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_BODY = 16 * 1024
EMAIL = re.compile(r"[^\s@<>;,]+@[^\s@<>;,]+\.[^\s@<>;,]+\Z")
FIELD_LIMITS = {"name": 120, "email": 254, "subject": 180, "message": 4000}


def validate(data):
    if not isinstance(data, dict):
        raise ValueError("Invalid form submission.")
    # An invisible field is a low-friction first-line bot filter.
    if data.get("website"):
        raise ValueError("Invalid form submission.")
    result = {}
    for field, limit in FIELD_LIMITS.items():
        value = data.get(field)
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValueError(f"Please enter a valid {field} (maximum {limit} characters).")
        value = value.strip()
        if "\x00" in value or (field != "message" and any(c in value for c in "\r\n")):
            raise ValueError(f"Please enter a valid {field}.")
        result[field] = value
    if not EMAIL.fullmatch(result["email"]):
        raise ValueError("Please enter a valid email address.")
    return result


class RateLimiter:
    """Bounded in-memory sliding-window limiter: per sender and global."""
    def __init__(self, per_sender=3, window=900, global_max=8, global_window=60, daily_max=80):
        self.per_sender, self.window = per_sender, window
        self.global_max, self.global_window = global_max, global_window
        self.senders = OrderedDict()
        self.global_requests = deque()
        self.daily_max = daily_max
        self.daily_requests = deque()
        self.lock = threading.Lock()

    def allow(self, email, now=None):
        now = time.monotonic() if now is None else now
        email = email.casefold()
        with self.lock:
            while self.global_requests and self.global_requests[0] <= now - self.global_window:
                self.global_requests.popleft()
            while self.daily_requests and self.daily_requests[0] <= now - 86400:
                self.daily_requests.popleft()
            requests = self.senders.pop(email, deque())
            while requests and requests[0] <= now - self.window:
                requests.popleft()
            self.senders[email] = requests
            while len(self.senders) > 2000:
                self.senders.popitem(last=False)
            if (len(requests) >= self.per_sender or len(self.global_requests) >= self.global_max
                    or len(self.daily_requests) >= self.daily_max):
                return False
            requests.append(now)
            self.global_requests.append(now)
            self.daily_requests.append(now)
            return True


def build_message(fields, sender, recipient):
    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Reply-To"] = fields["email"]
    message["Subject"] = "Clarisyn website enquiry: " + fields["subject"]
    message.set_content(
        f"Name: {fields['name']}\nEmail: {fields['email']}\n\n{fields['message']}\n"
    )
    return message


def send_message(fields):
    host = os.environ["SMTP_HOST"]
    username = os.environ.get("SMTP_USERNAME", "")
    password = os.environ.get("SMTP_PASSWORD", "")
    sender = os.environ["SMTP_FROM"]
    recipient = os.environ.get("CONTACT_TO", "contact@clarisyn.com.au")
    security = os.environ.get("SMTP_SECURITY", "starttls").lower()
    port = int(os.environ.get("SMTP_PORT", "465" if security == "ssl" else "587"))
    if security not in {"ssl", "starttls"}:
        raise ValueError("SMTP_SECURITY must be ssl or starttls")
    if bool(username) != bool(password) or not EMAIL.fullmatch(sender) or not EMAIL.fullmatch(recipient):
        raise ValueError("SMTP settings incomplete")
    context = ssl.create_default_context()
    if security == "ssl":
        connection = smtplib.SMTP_SSL(host, port, timeout=12, context=context)
    else:
        connection = smtplib.SMTP(host, port, timeout=12)
    with connection as smtp:
        if security == "starttls":
            smtp.ehlo()
            smtp.starttls(context=context)
            smtp.ehlo()
        if username:
            smtp.login(username, password)
        refused = smtp.send_message(build_message(fields, sender, recipient), from_addr=sender, to_addrs=[recipient])
        if refused:
            raise smtplib.SMTPRecipientsRefused(refused)


class Handler(BaseHTTPRequestHandler):
    limiter = RateLimiter()
    sender = staticmethod(send_message)
    # Same-origin by default; production origins are explicitly allowlisted.
    allowed_origins = frozenset(
        x.strip().rstrip("/") for x in os.getenv(
            "ALLOWED_ORIGINS", "https://clarisyn.com.au,https://www.clarisyn.com.au"
        ).split(",") if x.strip()
    )

    def log_message(self, *args):
        # Do not collect visitor names, email addresses, request bodies or tokens.
        pass

    def reply(self, status, payload):
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self):
        if self.path == "/health":
            self.reply(200, {"ok": True})
        else:
            self.reply(404, {"error": "Not found."})

    def do_POST(self):
        if self.path != "/contact":
            self.reply(404, {"error": "Not found."})
            return
        origin = self.headers.get("Origin")
        if origin and origin.rstrip("/") not in self.allowed_origins:
            self.reply(403, {"error": "This origin is not allowed."})
            return
        if self.headers.get_content_type() != "application/json":
            self.reply(415, {"error": "Please use the website contact form."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_BODY:
            self.reply(413 if length > MAX_BODY else 400, {"error": "Invalid request size."})
            return
        try:
            self.connection.settimeout(10)
            data = json.loads(self.rfile.read(length))
        except (ValueError, UnicodeError, TimeoutError):
            self.reply(400, {"error": "Please check your form and try again."})
            return
        try:
            fields = validate(data)
        except ValueError as exc:
            self.reply(400, {"error": str(exc)})
            return
        if not self.limiter.allow(fields["email"]):
            self.reply(429, {"error": "Too many enquiries. Please wait before trying again."})
            return
        try:
            self.sender(fields)
        except Exception:
            # Fail closed. Do not claim delivery or expose credentials/SMTP errors.
            print("Contact delivery failed; check SMTP configuration and provider availability.", flush=True)
            self.reply(503, {"error": "Your message could not be sent. Please try again or email us directly."})
            return
        self.reply(200, {"ok": True, "message": "Thank you. Your message has been sent."})


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", 8080), Handler)
    print("Contact API listening on port 8080", flush=True)
    server.serve_forever()
