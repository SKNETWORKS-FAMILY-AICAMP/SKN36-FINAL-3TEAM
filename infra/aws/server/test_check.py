"""check.py의 시험. 이 컴퓨터에 띄운 가짜 서버만 쓴다."""

import json
import subprocess
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace
from unittest.mock import patch

import check

CSRF = "/api/v1/auth/csrf"
SESSION = "/api/v1/auth/session"
ADMIN_SESSION = "/api/v1/admin/auth/session"
CONSENTS = "/api/v1/consents/current?language=en"
JSON = {"Content-Type": "application/json"}
ITEMS = [{"kind": kind, "version": "v1", "language": "en", "content": "text"} for kind in ("terms", "privacy")]
ENV = {"ALLOWED_HOSTS": "app.example.com", "ADMIN_HOSTS": "admin.example.com", "POSTGRES_HOST": "db.example.com"}


class FakeServer(BaseHTTPRequestHandler):
    answers = {}

    def do_GET(self):
        answer = self.answers.get((self.headers["Host"], self.path)) or self.answers.get(self.path)
        status, headers, body = answer or (200, {"Content-Type": "text/html"}, "<html></html>")
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *args):
        pass


class CheckTests(unittest.TestCase):
    def setUp(self):
        server = HTTPServer(("127.0.0.1", 0), FakeServer)
        threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        for change in (
            patch.object(check, "SERVER", f"http://127.0.0.1:{server.server_port}"),
            patch.dict(check.os.environ, ENV),
        ):
            change.start()
            self.addCleanup(change.stop)
        FakeServer.answers = {
            "/healthz": (200, {}, "ok"),
            CSRF: (204, {"Set-Cookie": "csrftoken=x; Path=/"}, ""),
            CONSENTS: (200, JSON, json.dumps({"items": ITEMS})),
            SESSION: (401, JSON, "{}"),
            ADMIN_SESSION: (401, JSON, "{}"),
            ("app.example.com", ADMIN_SESSION): (404, JSON, "{}"),
            ("admin.example.com", SESSION): (404, JSON, "{}"),
        }

    def test_passes(self):
        check.check_server()
        check.check_api()

    def test_redirects_are_not_followed(self):
        moved = (302, {"Location": "/login.html"}, "")
        for path, run in [("/healthz", check.check_server), (CSRF, check.check_api), (CONSENTS, check.check_api)]:
            with self.subTest(path), patch.dict(FakeServer.answers, {path: moved}):
                with self.assertRaisesRegex(AssertionError, "answered 302"):
                    run()

    def test_api_needs_json_with_every_field(self):
        missing = [{**ITEMS[0], "content": ""}, ITEMS[1]]
        for label, headers, body in [
            ("HTML", {"Content-Type": "text/html"}, "<html></html>"),
            ("HTML인데 JSON이라고 적음", JSON, "<html></html>"),
            ("목록이 아님", JSON, "[]"),
            ("items가 없음", JSON, "{}"),
            ("필드가 없음", JSON, json.dumps({"items": [{"kind": "terms"}, {"kind": "privacy"}]})),
            ("내용이 비어 있음", JSON, json.dumps({"items": missing})),
            ("개인정보 문구가 없음", JSON, json.dumps({"items": ITEMS[:1]})),
        ]:
            with self.subTest(label), patch.dict(FakeServer.answers, {CONSENTS: (200, headers, body)}):
                with self.assertRaises(AssertionError):
                    check.check_api()

    def test_empty_consent_text_is_not_a_failure(self):
        for message, error in [("Consent text is missing.", check.NotReady), ("Something else", AssertionError)]:
            answer = (503, JSON, json.dumps({"error": {"message": message}}))
            with self.subTest(message), patch.dict(FakeServer.answers, {CONSENTS: answer}):
                with self.assertRaises(error):
                    check.check_api()

    def check_sites(self, returncode=0, output=b"", error=None, **values):
        result = SimpleNamespace(returncode=returncode, stdout=output)
        with (
            patch.dict(check.os.environ, values),
            patch.object(check.subprocess, "run", return_value=result, side_effect=error) as run,
        ):
            check.check_sites()
        self.assertEqual(run.call_args.args[0][1:], ["manage.py", "check", "--deploy", "--tag", "sites"])

    def test_sites_are_separated(self):
        self.check_sites()
        open_api = (401, JSON, "{}")
        for path in [("app.example.com", ADMIN_SESSION), ("admin.example.com", SESSION)]:
            with self.subTest(path), patch.dict(FakeServer.answers, {path: open_api}):
                with self.assertRaisesRegex(AssertionError, "answered 401, not 404"):
                    self.check_sites()

    def test_address_check_must_run_and_pass(self):
        for reason, result in [
            ("is wrong", {"returncode": 1, "output": b"?: (accounts.E004) ..."}),
            ("stopped with an error", {"returncode": 1, "output": b"Traceback ... ImproperlyConfigured"}),
            ("stopped with an error", {"returncode": -9}),
            ("could not run", {"error": FileNotFoundError()}),
            ("could not run", {"error": subprocess.TimeoutExpired("manage.py", 60)}),
        ]:
            with self.subTest(result), self.assertRaisesRegex(AssertionError, reason):
                self.check_sites(**result)

    def test_one_missing_address_is_a_failure(self):
        for name in ["ALLOWED_HOSTS", "ADMIN_HOSTS"]:
            for run in [self.check_sites, check.check_api]:
                with self.subTest(name), patch.dict(check.os.environ, {name: ""}):
                    with self.assertRaisesRegex(AssertionError, "is missing"):
                        run()

    def test_no_address_before_and_after_cloudfront(self):
        for ready, error in [("", check.NotReady), ("true", AssertionError)]:
            values = {"ALLOWED_HOSTS": "", "ADMIN_HOSTS": "", "SITES_READY": ready}
            for run in [self.check_sites, check.check_api]:
                with self.subTest(ready=ready), patch.dict(check.os.environ, values):
                    with self.assertRaisesRegex(error, "CloudFront"):
                        run()

    def test_csrf_needs_its_cookie(self):
        with patch.dict(FakeServer.answers, {CSRF: (204, {}, "")}), self.assertRaises(AssertionError):
            check.check_api()


if __name__ == "__main__":
    unittest.main()
