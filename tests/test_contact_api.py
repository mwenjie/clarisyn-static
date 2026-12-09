import importlib.util
import json
import os
from pathlib import Path
import threading
import unittest
from unittest.mock import patch, MagicMock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

spec = importlib.util.spec_from_file_location("contact_server", Path(__file__).resolve().parents[1] / "contact-api/server.py")
api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)

VALID = {"name": "Example Client", "email": "client@example.invalid", "subject": "Analytics", "message": "An example request.", "website": ""}

class ValidationTests(unittest.TestCase):
    def test_required_and_length(self):
        self.assertEqual(api.validate(VALID)["email"], VALID["email"])
        for field in ("name", "email", "subject", "message"):
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    api.validate({**VALID, field: ""})
        for data in ({**VALID, "email": "invalid"}, {**VALID, "website": "spam"},
                     {**VALID, "subject": "Bad\nBcc: x@example.invalid"},
                     {**VALID, "message": "x" * 4001}, [], None):
            with self.assertRaises(ValueError):
                api.validate(data)

    def test_rate_limit(self):
        limiter = api.RateLimiter()
        for i in range(3):
            self.assertTrue(limiter.allow(VALID["email"], now=i))
        self.assertFalse(limiter.allow(VALID["email"], now=3))
        self.assertTrue(limiter.allow(VALID["email"], now=901))
        burst = api.RateLimiter(global_max=2)
        self.assertTrue(burst.allow("a@example.invalid", now=0))
        self.assertTrue(burst.allow("b@example.invalid", now=1))
        self.assertFalse(burst.allow("c@example.invalid", now=2))
        daily = api.RateLimiter(daily_max=2)
        self.assertTrue(daily.allow("a@example.invalid", now=0))
        self.assertTrue(daily.allow("b@example.invalid", now=61))
        self.assertFalse(daily.allow("c@example.invalid", now=122))

    def test_email_envelope_and_reply_to(self):
        msg = api.build_message(api.validate(VALID), "sender@example.invalid", "recipient@example.invalid")
        self.assertEqual(msg["From"], "sender@example.invalid")
        self.assertEqual(msg["To"], "recipient@example.invalid")
        self.assertEqual(msg["Reply-To"], VALID["email"])
        self.assertIn(VALID["message"], msg.get_content())

    def test_secure_smtp_transport(self):
        env = {"SMTP_HOST": "smtp.example.invalid", "SMTP_PORT": "587", "SMTP_SECURITY": "starttls", "SMTP_USERNAME": "example", "SMTP_PASSWORD": "test-only", "SMTP_FROM": "sender@example.invalid", "CONTACT_TO": "recipient@example.invalid"}
        with patch.dict(os.environ, env, clear=False), patch.object(api.smtplib, "SMTP") as smtp:
            connection = smtp.return_value.__enter__.return_value
            connection.send_message.return_value = {}
            api.send_message(api.validate(VALID))
            connection.starttls.assert_called_once()
            connection.login.assert_called_once_with("example", "test-only")
            kwargs = connection.send_message.call_args.kwargs
            self.assertEqual(kwargs["to_addrs"], ["recipient@example.invalid"])


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.deliveries = []
        class TestHandler(api.Handler):
            allowed_origins = {"https://clarisyn.com.au"}
            limiter = api.RateLimiter()
            sender = staticmethod(self.deliveries.append)
        self.handler = TestHandler
        self.server = api.ThreadingHTTPServer(("127.0.0.1", 0), TestHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, path="/contact", payload=VALID, origin="https://clarisyn.com.au", content_type="application/json"):
        data = json.dumps(payload).encode()
        req = Request(self.base+path, data=data, headers={"Content-Type": content_type, "Origin": origin})
        try:
            with urlopen(req, timeout=3) as res:
                return res.status, json.load(res)
        except HTTPError as exc:
            return exc.code, json.load(exc)

    def test_health_and_success(self):
        with urlopen(self.base+"/health") as res:
            self.assertTrue(json.load(res)["ok"])
        status, body = self.request()
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(self.deliveries, [api.validate(VALID)])

    def test_validation_and_cross_origin(self):
        self.assertEqual(self.request(payload={**VALID, "email":"bad"})[0], 400)
        self.assertEqual(self.request(payload={**VALID, "website":"spam"})[0], 400)
        self.assertEqual(self.request(origin="https://untrusted.example.invalid")[0], 403)
        self.assertEqual(self.request(content_type="text/plain")[0], 415)
        self.assertEqual(self.request(payload={**VALID,"message":"x"*17000})[0],413)
        self.assertEqual(self.deliveries, [])

    def test_provider_failure_is_not_success(self):
        self.handler.sender = staticmethod(MagicMock(side_effect=OSError("SMTP unavailable")))
        status, body = self.request()
        self.assertEqual(status, 503)
        self.assertNotIn("ok", body)
        self.assertNotIn("SMTP unavailable", body["error"])

    def test_rate_limit_is_enforced(self):
        for _ in range(3):
            self.assertEqual(self.request()[0], 200)
        self.assertEqual(self.request()[0], 429)
        self.assertEqual(len(self.deliveries), 3)

if __name__ == "__main__":
    unittest.main()
