import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import jwt
import requests
from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount
from allauth.usersessions.models import UserSession
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.core import mail
from django.core.management import call_command
from django.db import connection, transaction
from django.http import HttpResponse
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from accounts import auth, consents, google, login_limits, mailer
from accounts.checks import check_email, check_google
from accounts.models import ConsentRecord, DeletionCode, DeletionRequest, LoginAttempt, User
from accounts.test_consents import add_version
from accounts.test_login import AGREE_ALL, API, FAST_HASH, ApiTestCase, Browser

CALLBACK = "https://app.example.com/api/v1/auth/google/callback"
FAILED = "/login?error=google"
SIGNED_OFF = {"pending": False, "displayName": None, "email": None}
APP = {"client_id": "client-1", "secret": "SECRET-CLIENT"}
# 운영 서버. backend/.env에 TEST_DATA_*가 있어도 결과가 같도록 비운다.
PRODUCTION = {"APP_ENV": "production", "TEST_DATA_HOST": "", "TEST_DATA_DB": ""}
USE_GOOGLE = override_settings(
    **PRODUCTION,
    GOOGLE_CLIENT_ID=APP["client_id"],
    GOOGLE_CLIENT_SECRET=APP["secret"],
    GOOGLE_CALLBACK_URL=CALLBACK,
    SOCIALACCOUNT_PROVIDERS={
        "google": {"APP": APP, "SCOPE": ["openid", "email", "profile"], "OAUTH_PKCE_ENABLED": True}
    },
)
USE_EMAIL = override_settings(EMAIL_SENDER="console", DEBUG=True, APP_ENV="")  # 내 컴퓨터


# Google이 지금 주인을 보증하지 않는 이메일. 마지막은 저장된 주소와 같지만 회사가 Workspace를 그만둔 경우
UNOWNED = [
    {"email": "a@naver.com", "hd": None},
    {"email": "a@gmail.com", "email_verified": False},
    {"email": None},
    {"email": "sample@example.com", "hd": None},
]


class FakeGoogle:
    """Google의 토큰 주소를 대신한다. 실제 Google에는 연결하지 않는다."""

    def __init__(self):
        self.claims, self.calls, self.answer = {}, [], None

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs.get("data")))
        if isinstance(self.answer, Exception):
            raise self.answer
        response = requests.Response()
        response.status_code = 200
        response.headers["content-type"] = "application/json"
        # 받은 곳이 Google의 주소이고 TLS로 직접 받으므로 서명은 확인하지 않는다.
        token = jwt.encode(self.claims, "x" * 32, algorithm="HS256")
        body = {"access_token": "SECRET-TOKEN", "expires_in": 3600, "id_token": token}
        is_text = isinstance(self.answer, str)
        response._content = (self.answer if is_text else json.dumps(self.answer or body)).encode()
        return response


class GoogleBrowser(Browser):
    def start(self, **form):
        self.get("/auth/csrf")
        form = {"csrfmiddlewaretoken": self.client.cookies["csrftoken"].value, **form}
        return self.client.post(f"{API}/auth/google/start", form)

    def come_back(self, start, **query):
        """Google 화면에서 계정을 고르고 돌아온 것과 같다."""
        state = parse_qs(urlsplit(start["Location"]).query)["state"][0]
        return self.client.get(f"{API}/auth/google/callback", {"code": "SECRET-CODE", "state": state, **query})

    def agree(self, consents=AGREE_ALL, language="ko"):
        return self.send("post", "/auth/google/signup", {"language": language, "consents": consents})

    def pending(self):
        return self.get("/auth/google/signup").json()

    @property
    def key(self):
        return self.client.cookies["sessionid"].value


@USE_GOOGLE
@FAST_HASH
class GoogleTestCase(ApiTestCase):
    def setUp(self):
        super().setUp()  # self.user는 UP 회원
        for kind in consents.Kind.values:
            add_version(kind)
        self.browser = GoogleBrowser()
        self.google = FakeGoogle()
        patcher = patch("requests.Session.request", lambda _, *args, **kwargs: self.google.request(*args, **kwargs))
        patcher.start()
        self.addCleanup(patcher.stop)

    def visit(self, browser=None, uid="g-1", form=(), query=(), **claims):
        """버튼을 누르고 Google에서 돌아온다. claims의 값이 None이면 뺀다."""
        browser = browser or self.browser
        start = browser.start(**dict(form))
        self.choose_account(start, uid, **claims)
        return browser.come_back(start, **dict(query))

    def choose_account(self, start, uid="g-1", **claims):
        """Google이 돌려줄 ID 토큰을 정한다."""
        sent = parse_qs(urlsplit(start["Location"]).query)
        now = int(time.time())
        claims = {
            "iss": "https://accounts.google.com",
            "aud": "client-1",
            "sub": uid,
            "iat": now,
            "exp": now + 3600,
            "nonce": sent["nonce"][0],
            "email": "sample@example.com",
            "email_verified": True,
            "hd": "example.com",  # Google Workspace 계정
            "name": "Sample Name",
            "picture": "https://example.com/SECRET-PICTURE",
            **claims,
        }
        self.google.claims = {key: value for key, value in claims.items() if value is not None}

    def assertGoesTo(self, response, path):
        self.assertEqual((response.status_code, response["Location"]), (302, path))
        self.assertIn("no-store", response["Cache-Control"])

    def join(self, browser=None, **claims):
        browser = browser or self.browser
        self.assertGoesTo(self.visit(browser, **claims), "/signup/terms")
        response = browser.agree()
        self.assertEqual(response.status_code, 201, response.content)
        return User.objects.get(pk=response.json()["user"]["id"])


class StartTests(GoogleTestCase):
    def test_goes_to_google_with_the_registered_address(self):
        response = self.browser.start(next="/my")
        self.assertIn("no-store", response["Cache-Control"])
        url = urlsplit(response["Location"])
        self.assertEqual(f"{url.scheme}://{url.netloc}{url.path}", "https://accounts.google.com/o/oauth2/v2/auth")
        query = {key: value[0] for key, value in parse_qs(url.query).items()}
        self.assertEqual(set(query.pop("scope").split()), {"openid", "email", "profile"})
        self.assertTrue(query.pop("state") and query.pop("nonce") and query.pop("code_challenge"))
        self.assertEqual(
            query,
            {
                "client_id": "client-1",
                "redirect_uri": CALLBACK,  # 요청의 Host와 상관없다.
                "response_type": "code",
                "code_challenge_method": "S256",
                "prompt": "select_account",
            },
        )

    def test_every_missing_setting_refuses(self):
        for name in ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_CALLBACK_URL"]:
            with self.subTest(name), self.settings(**{name: ""}), self.assertLogs("accounts.google"):
                self.assertGoesTo(self.browser.start(), FAILED)
        self.assertEqual(self.browser.login().status_code, 200)

    def test_settings_check(self):
        self.assertEqual(check_google(None), [])
        for url in ["", CALLBACK.replace("https", "http"), CALLBACK + "/", "https://app.example.com/"]:
            with self.subTest(url), self.settings(GOOGLE_CALLBACK_URL=url):
                self.assertEqual([item.id for item in check_google(None)], ["accounts.W003"])
        # AWS는 주소를 먼저 만든다. ID와 비밀 값을 넣기 전에는 경고하지 않고, 하나만 넣으면 경고한다.
        with self.settings(GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET=""):
            self.assertEqual(check_google(None), [])
        with self.settings(GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET="", GOOGLE_CALLBACK_URL=""):
            self.assertEqual(check_google(None), [])

    def test_needs_csrf_token_and_post(self):
        self.assertEqual(self.browser.client.post(f"{API}/auth/google/start").status_code, 403)
        self.assertEqual(self.browser.client.get(f"{API}/auth/google/start").status_code, 405)

    def test_logged_in_member_stays(self):
        self.browser.login()
        self.assertGoesTo(self.browser.start(next="/settings"), "/my")
        self.assertEqual(self.browser.get("/auth/session").json()["user"]["id"], str(self.user.pk))

    def seconds_left(self, browser):
        ends = Session.objects.get(pk=browser.key).expire_date
        return (ends - timezone.now()).total_seconds()

    def test_unfinished_login_ends_in_30_minutes(self):
        self.browser.start()
        self.assertAlmostEqual(self.seconds_left(self.browser), 30 * 60, delta=5)
        ends = Session.objects.get(pk=self.browser.key).expire_date
        self.browser.pending()  # 다른 요청을 계속 보내도 늘어나지 않는다.
        self.assertEqual(Session.objects.get(pk=self.browser.key).expire_date, ends)
        # 그만두거나 실패하고 돌아와도 그대로 끝난다.
        self.assertGoesTo(self.visit(query={"error": "access_denied", "code": ""}), FAILED)
        self.assertAlmostEqual(self.seconds_left(self.browser), 30 * 60, delta=5)
        key = self.browser.key
        Session.objects.filter(pk=key).update(expire_date=timezone.now() - timedelta(seconds=1))
        call_command("clearsessions")
        self.assertFalse(Session.objects.filter(pk=key).exists())

    def test_finished_login_lasts_90_days(self):
        """로그인을 마치면 시작할 때의 30분이 따라오지 않는다."""
        day = 24 * 60 * 60
        self.join()  # Google 가입
        self.assertAlmostEqual(self.seconds_left(self.browser), 90 * day, delta=60)
        again = GoogleBrowser()
        self.assertGoesTo(self.visit(again), "/my")  # Google 로그인
        self.assertAlmostEqual(self.seconds_left(again), 90 * day, delta=60)
        other = GoogleBrowser()
        other.start()
        other.login()  # Google을 그만두고 UP로 로그인
        self.assertAlmostEqual(self.seconds_left(other), 90 * day, delta=60)
        for browser in [self.browser, again, other]:
            browser.start()  # 로그인한 뒤에 눌러도 짧아지지 않는다.
            self.assertAlmostEqual(self.seconds_left(browser), 90 * day, delta=60)
            self.assertEqual(browser.get("/auth/session").status_code, 200)

    def test_too_many_starts_are_stopped(self):
        """쿠키 없이 계속 눌러도 세션이 끝없이 늘지 않는다."""
        for _ in range(30):
            self.assertIn("accounts.google.com", GoogleBrowser().start()["Location"])
        for _ in range(3):
            self.assertGoesTo(GoogleBrowser().start(), FAILED)
        self.assertEqual(Session.objects.count(), 30)
        self.assertEqual(LoginAttempt.objects.count(), 30)  # 막힌 요청은 세지 않는다.
        # 같은 IP의 비밀번호 로그인과 다른 IP는 막히지 않는다.
        self.assertEqual(self.browser.login().status_code, 200)
        self.assertIn("accounts.google.com", GoogleBrowser("203.0.113.9").start()["Location"])
        LoginAttempt.objects.update(created_at=timezone.now() - timedelta(seconds=61))
        self.assertIn("accounts.google.com", GoogleBrowser().start()["Location"])

    def test_wrong_passwords_do_not_stop_google(self):
        now = timezone.now()
        key = login_limits.make_key("ip", "203.0.113.1")
        LoginAttempt.objects.bulk_create(LoginAttempt(id_key="a", ip_key=key, created_at=now) for _ in range(30))
        self.assertEqual(self.browser.login().status_code, 429)
        self.assertIn("accounts.google.com", self.browser.start()["Location"])

    def test_unknown_ip_does_not_start(self):
        with self.settings(ALLAUTH_TRUSTED_PROXY_COUNT=1), self.assertLogs("accounts.login_limits"):
            self.assertGoesTo(self.browser.start(), FAILED)
        self.assertFalse(Session.objects.exists())

    def test_coming_back_without_starting_makes_no_session(self):
        for _ in range(3):
            response = GoogleBrowser().client.get(f"{API}/auth/google/callback", {"code": "x", "state": "x"})
            self.assertGoesTo(response, FAILED)
            GoogleBrowser().pending()
        self.assertFalse(Session.objects.exists())

    def test_starting_again_does_not_keep_the_waiting_signup_longer(self):
        self.visit()
        ends = timezone.now() + timedelta(minutes=10)
        store = self.browser.client.session
        store.set_expiry(ends)
        store.save()
        self.browser.start()
        self.assertAlmostEqual(self.seconds_left(self.browser), 10 * 60, delta=5)
        self.assertTrue(self.browser.pending()["pending"])

    def test_next_is_only_a_known_path(self):
        self.join()
        for path, expected in [
            ("/settings", "/settings"),
            ("/my/history", "/my/history"),
            ("https://evil.example.com/my", "/my"),
            ("//evil.example.com", "/my"),
            ("/\\evil.example.com", "/my"),
            ("/my?next=//evil", "/my"),
            ("/nowhere", "/my"),
            ("javascript:alert(1)", "/my"),
            ("", "/my"),
        ]:
            with self.subTest(path):
                self.assertGoesTo(self.visit(GoogleBrowser(), form={"next": path}), expected)


class CallbackTests(GoogleTestCase):
    def assertRefused(self, response):
        self.assertGoesTo(response, FAILED)
        self.assertEqual(self.browser.pending(), SIGNED_OFF)
        self.assertEqual(self.browser.get("/auth/session").status_code, 401)
        self.assertEqual((User.objects.count(), SocialAccount.objects.count()), (1, 0))

    def test_wrong_tokens(self):
        now = int(time.time())
        for name, claims in {
            "nonce가 다름": {"nonce": "other"},
            "nonce가 없음": {"nonce": None},
            "발급자가 다름": {"iss": "https://evil.example.com"},
            "발급자가 없음": {"iss": None},
            "다른 앱의 토큰": {"aud": "client-2"},
            "받는 곳이 없음": {"aud": None},
            "만료됨": {"exp": now - 10},
            "고유 번호가 없음": {"sub": None},
            "고유 번호가 빈칸": {"sub": ""},
            "이메일이 없음": {"email": None},
            "이메일이 틀림": {"email": "not-an-email"},
        }.items():
            with self.subTest(name):
                self.assertRefused(self.visit(**claims))

    def test_wrong_answers(self):
        for answer in [
            requests.ConnectionError("SECRET"),
            requests.Timeout("SECRET"),
            {"error": "invalid_grant"},
            {"access_token": "x"},  # id_token이 없음. 사용자 정보 주소로 넘어가지 않아야 한다.
            {"access_token": "x", "id_token": "not-a-token"},
            ["not", "an", "object"],
            "<html>502</html>",  # 장애 때 JSON이 아닌 화면이 올 수 있다.
        ]:
            with self.subTest(str(answer)), self.assertLogs("accounts.google") as logs:
                self.google.answer, self.google.calls = answer, []
                self.assertRefused(self.visit())
                self.assertEqual(len(self.google.calls), 1)
                self.assertNotIn("SECRET", str(logs.output))

    def test_cancel_and_bad_callbacks(self):
        self.assertRefused(self.browser.come_back(self.browser.start(), code="", error="access_denied"))
        client, path = self.browser.client, f"{API}/auth/google/callback"
        for query in ["", "?code=x", "?code=x&state=unknown", "?error=server_error", "?state="]:
            with self.subTest(query):
                self.assertRefused(client.get(path + query))
        self.assertEqual(client.post(path).status_code, 403)
        self.assertEqual(self.google.calls, [])

    def test_state_belongs_to_one_browser_and_works_once(self):
        start = self.browser.start()
        self.assertGoesTo(GoogleBrowser().come_back(start), FAILED)
        self.visit()
        self.browser.agree()
        self.browser.send("post", "/auth/logout")
        start = self.browser.start()
        self.google.claims["nonce"] = parse_qs(urlsplit(start["Location"]).query)["nonce"][0]
        self.assertGoesTo(self.browser.come_back(start), "/my")
        self.browser.send("post", "/auth/logout")
        self.assertGoesTo(self.browser.come_back(start), FAILED)
        self.assertEqual(self.browser.get("/auth/session").status_code, 401)

    def test_state_expires(self):
        start = self.browser.start()
        now = time.time()
        with patch("allauth.socialaccount.internal.statekit.time.time", lambda: now + 601):
            self.assertRefused(self.browser.come_back(start))

    def test_member_who_logged_in_in_another_tab_stays(self):
        """다른 탭에서 UP로 로그인했으면, 늦게 돌아온 Google 로그인으로 계정이 바뀌지 않는다."""
        start = self.browser.start()
        self.browser.login()
        self.assertGoesTo(self.browser.come_back(start), FAILED)
        self.assertEqual(self.browser.get("/auth/session").json()["user"]["id"], str(self.user.pk))
        self.assertEqual(self.browser.pending(), SIGNED_OFF)

    def test_code_is_exchanged_with_pkce_at_google(self):
        self.visit()
        [(method, url, data)] = self.google.calls
        self.assertEqual((method, url), ("POST", "https://oauth2.googleapis.com/token"))
        self.assertEqual((data["redirect_uri"], data["code"]), (CALLBACK, "SECRET-CODE"))
        self.assertGreaterEqual(len(data["code_verifier"]), 43)

    def test_nothing_secret_is_logged_or_saved(self):
        with self.assertLogs(level="DEBUG") as logs:
            logging.debug("기록이 하나도 없으면 assertLogs가 실패한다.")
            self.join()
        text = "\n".join(line for line in logs.output if "django.db" not in line)
        saved = str([session.get_decoded() for session in Session.objects.all()])
        saved += str(list(SocialAccount.objects.values()))
        for secret in ["SECRET", "sample@", "Sample Name"]:
            self.assertNotIn(secret, text)
        for secret in ["SECRET", "sample@", "Sample Name"]:
            self.assertNotIn(secret, saved)


class SignupTests(GoogleTestCase):
    def test_new_member(self):
        self.assertGoesTo(self.visit(), "/signup/terms")
        # 동의하기 전에는 회원도 로그인도 없다.
        self.assertEqual((User.objects.count(), SocialAccount.objects.count()), (1, 0))
        self.assertEqual(self.browser.get("/auth/session").status_code, 401)
        self.assertEqual(
            self.browser.pending(),
            {"pending": True, "displayName": "Sample Name", "email": "sample@example.com"},
        )
        waiting = self.browser.key

        body = self.browser.agree().json()
        self.assertEqual(
            body,
            {
                "user": {
                    "id": body["user"]["id"],
                    "displayName": "Sample Name",
                    "memberType": "general",
                    "loginMethod": "google",
                    "language": "ko",
                },
                "deletionPending": False,
                "requiredConsents": [],
                "recordingConsentValid": False,
            },
        )
        self.assertEqual(self.browser.get("/auth/session").json(), body)
        self.assertEqual(self.browser.pending(), SIGNED_OFF)
        self.assertFalse(Session.objects.filter(pk=waiting).exists())
        user = User.objects.get(pk=body["user"]["id"])
        self.assertFalse(user.has_usable_password() or user.is_staff or user.is_superuser)
        self.assertNotIn("g-1", user.username)
        self.assertEqual(list(SocialAccount.objects.values_list("user", "uid", "extra_data")), [(user.pk, "g-1", {})])
        self.assertTrue(EmailAddress.objects.get(user=user).verified)
        self.assertEqual(ConsentRecord.objects.filter(user=user, language="ko").count(), 2)
        self.assertEqual(UserSession.objects.filter(user=user).count(), 1)

    def test_waiting_starts_a_new_session(self):
        """로그인 전의 세션 번호를 아는 사람이 가입을 이어받을 수 없다."""
        self.browser.start()
        known = GoogleBrowser()
        known.client.cookies["sessionid"] = self.browser.key
        self.visit()
        self.assertEqual(known.pending(), SIGNED_OFF)

    def test_nothing_is_saved_unless_everything_is_right(self):
        terms, privacy = AGREE_ALL[:2]
        self.visit()
        for data, status, code, details in [
            ([terms], 400, "VALIDATION_ERROR", {"consents": "required"}),
            ([], 400, "VALIDATION_ERROR", {"consents": {"non_field_errors": "empty"}}),
            ([terms, terms], 400, "VALIDATION_ERROR", {"consents": "duplicate"}),
            ([terms, {**privacy, "agreed": False}], 400, "VALIDATION_ERROR", {"consents": {"1": {"agreed": "not_agreed"}}}),
            ([terms, privacy, {**terms, "kind": "recording_ai"}], 400, "VALIDATION_ERROR", {"consents": "invalid_choice"}),
            ([terms, {**privacy, "version": "v0"}], 409, "CONSENT_VERSION_CHANGED", None),
        ]:
            with self.subTest(code=code, details=details):
                self.assertError(self.browser.agree(data), status, code, details)
        with patch("accounts.auth.UserSession.objects.create_from_request", side_effect=OSError):
            self.browser.client.raise_request_exception = False
            self.assertEqual(self.browser.agree().status_code, 500)
        self.assertEqual(self.browser.get("/auth/session").status_code, 401)
        self.assertEqual((User.objects.count(), SocialAccount.objects.count(), ConsentRecord.objects.count()), (1, 0, 0))
        self.assertTrue(self.browser.pending()["pending"])  # 고쳐서 다시 보낼 수 있다.
        self.assertEqual(self.browser.agree().status_code, 201)
        self.assertError(self.browser.agree(), 409, "INVALID_STATE")

    def test_waiting_ends(self):
        self.visit()
        now = time.time()
        with patch("accounts.google.time.time", lambda: now + 29 * 60):
            self.assertTrue(self.browser.pending()["pending"])
        with patch("accounts.google.time.time", lambda: now + 30 * 60):
            self.assertEqual(self.browser.pending(), SIGNED_OFF)
            self.assertError(self.browser.agree(), 409, "INVALID_STATE")
        for _ in range(2):
            self.assertEqual(self.browser.send("delete", "/auth/google/signup").status_code, 204)
            self.assertEqual(self.browser.pending(), SIGNED_OFF)
            self.assertError(self.browser.agree(), 409, "INVALID_STATE")

    def test_name_and_email_do_not_stay_after_waiting(self):
        """시간이 지나거나, 그만두거나, 다른 기기에서 먼저 가입하면 세션 줄이 DB에서 사라진다."""
        now = time.time()

        def expire(send):
            with patch("accounts.google.time.time", lambda: now + 31 * 60):
                send()

        def join_elsewhere():
            self.join(GoogleBrowser(), uid="g-2")
            self.assertError(self.browser.agree(), 409, "INVALID_STATE")

        for name, end in {
            "시간이 지난 뒤 확인": lambda: expire(self.browser.pending),
            "시간이 지난 뒤 가입": lambda: expire(self.browser.agree),
            "그만두기": lambda: self.browser.send("delete", "/auth/google/signup"),
            "다른 기기에서 먼저 가입": join_elsewhere,
        }.items():
            with self.subTest(name):
                self.visit(uid="g-2")
                key = self.browser.key
                self.assertTrue(Session.objects.filter(pk=key).exists())
                end()
                self.assertFalse(Session.objects.filter(pk=key).exists())
                self.assertEqual(self.browser.pending(), SIGNED_OFF)

    def test_waiting_saved_before_the_email_check_cannot_join(self):
        """이메일의 주인을 확인하지 않던 때에 저장된 가입 대기로는 가입할 수 없다."""
        now = int(time.time())
        old = {"uid": "g-9", "email": "a@naver.com", "name": "Old", "at": now, "verified": True}
        for pending in [old, {**old, "owned": False}, {**old, "owned": "true"}, {"uid": "g-9", "email": "a@naver.com"}]:
            for send in [GoogleBrowser.agree, GoogleBrowser.pending]:
                with self.subTest(pending, send=send.__name__):
                    self.visit()
                    session = Session.objects.get(pk=self.browser.key)
                    store = SessionStore(session.session_key)
                    store[google.PENDING] = pending
                    store.save()
                    send(self.browser)
                    self.assertError(self.browser.agree(), 409, "INVALID_STATE")
                    self.assertEqual(self.browser.pending(), SIGNED_OFF)
                    self.assertFalse(Session.objects.filter(pk=session.pk).exists())
        self.assertFalse(SocialAccount.objects.exists())

    def test_waiting_session_ends_even_if_nobody_comes_back(self):
        self.visit()
        ends = Session.objects.get(pk=self.browser.key).expire_date
        self.assertAlmostEqual((ends - timezone.now()).total_seconds(), 30 * 60, delta=5)
        self.browser.pending()  # 계속 확인해도 늘어나지 않는다.
        self.assertEqual(Session.objects.get(pk=self.browser.key).expire_date, ends)
        key = self.browser.key
        Session.objects.filter(pk=key).update(expire_date=timezone.now() - timedelta(seconds=1))
        self.assertError(self.browser.agree(), 409, "INVALID_STATE")
        call_command("clearsessions")
        self.assertFalse(Session.objects.filter(pk=key).exists())
        # 가입한 뒤의 로그인은 원래대로 90일이다.
        self.join()
        ends = Session.objects.get(pk=self.browser.key).expire_date
        self.assertAlmostEqual((ends - timezone.now()).days, 89, delta=1)

    def test_giving_up_does_not_log_a_member_out(self):
        self.browser.login()
        self.assertEqual(self.browser.send("delete", "/auth/google/signup").status_code, 204)
        self.assertEqual(self.browser.get("/auth/session").status_code, 200)

    def test_csrf(self):
        self.visit()
        for method in ["post", "delete"]:
            response = getattr(self.browser.client, method)(f"{API}/auth/google/signup", content_type="application/json")
            self.assertError(response, 403, "CSRF_FAILED")
        self.assertTrue(self.browser.pending()["pending"])

    def test_same_email_never_joins_accounts(self):
        """이메일이 같은 UP 회원, 관리자, 다른 Google 회원과 합치지 않는다."""
        email = "sample@example.com"
        User.objects.filter(pk=self.user.pk).update(email=email)
        EmailAddress.objects.create(user=self.user, email=email, verified=True, primary=True)
        admin = User.objects.create_user("admin", email=email, is_staff=True)
        one = self.join()
        two = self.join(GoogleBrowser(), uid="g-2")
        self.assertEqual(len({one.pk, two.pk, admin.pk, self.user.pk}), 4)
        self.assertEqual(SocialAccount.objects.filter(user__in=[admin, self.user]).count(), 0)

    def test_only_an_address_google_vouches_for_can_join(self):
        unverified, external = "/login?error=google_unverified", "/login?error=google_external"
        for email, verified, hd, path in [
            ("a@gmail.com", True, None, "/signup/terms"),
            ("A@GMAIL.com", True, None, "/signup/terms"),
            ("a@school.edu", True, "school.edu", "/signup/terms"),
            ("a@gmail.com", False, None, unverified),
            ("a@school.edu", False, "school.edu", unverified),
            ("a@naver.com", False, None, unverified),
            ("a@naver.com", None, None, unverified),  # 인증 여부를 알려 주지 않음
            ("a@naver.com", True, None, external),
            ("a@naver.com", True, "", external),
            ("a@notgmail.com", True, None, external),
            ("a@gmail.com.example.com", True, None, external),
        ]:
            with self.subTest(email=email, verified=verified, hd=hd):
                browser = GoogleBrowser()
                self.assertGoesTo(self.visit(browser, email=email, email_verified=verified, hd=hd), path)
                self.assertEqual(browser.pending()["pending"], path == "/signup/terms")
                if path != "/signup/terms":
                    self.assertError(browser.agree(), 409, "INVALID_STATE")
                    # 거절한 사람의 이메일은 세션에도 남지 않는다.
                    saved = str([session.get_decoded() for session in Session.objects.all()])
                    self.assertNotIn("naver", saved)
        self.assertEqual((User.objects.count(), SocialAccount.objects.count()), (1, 0))

    def test_name_and_email_from_google(self):
        user = self.join(name="  이름\0 ", email="Jamie@Example.com")
        self.assertEqual((user.first_name, user.email), ("이름", "jamie@example.com"))
        self.assertTrue(EmailAddress.objects.get(user=user).verified)
        self.assertEqual(self.join(GoogleBrowser(), uid="g-2", name=None).first_name, "sample")
        self.assertEqual(len(self.join(GoogleBrowser(), uid="g-3", name="가" * 200).first_name), 150)


class ReturningTests(GoogleTestCase):
    def setUp(self):
        super().setUp()
        self.member = self.join()
        self.phone = GoogleBrowser("203.0.113.2")

    def test_found_by_google_number_not_email(self):
        # Google의 이메일과 이름이 바뀌어도 같은 회원이다. 이름은 가입할 때의 값을 쓴다.
        response = self.visit(self.phone, email="changed@example.com", name="Changed")
        self.assertGoesTo(response, "/my")
        body = self.phone.get("/auth/session").json()
        self.assertEqual(body["user"]["id"], str(self.member.pk))
        self.assertEqual((body["user"]["displayName"], body["user"]["language"]), ("Sample Name", "ko"))
        self.assertEqual(SocialAccount.objects.get().extra_data, {})
        self.assertEqual(UserSession.objects.filter(user=self.member).count(), 2)

    def assertEmail(self, email, verified=True):
        self.member.refresh_from_db()
        self.assertEqual(self.member.email, email)
        [row] = EmailAddress.objects.filter(user=self.member)
        self.assertEqual((row.email, row.verified, row.primary), (email, verified, True))

    def test_changed_email_is_saved_and_the_old_one_is_not_kept(self):
        self.browser.send("patch", "/me/settings", {"language": "zh"})
        agreed = list(ConsentRecord.objects.order_by("pk").values())
        self.assertGoesTo(self.visit(self.phone, email="New@Example.com"), "/my")
        self.assertEmail("new@example.com")
        self.assertEqual(self.member.language, "zh")
        self.assertEqual(SocialAccount.objects.get(uid="g-1").user, self.member)
        self.assertEqual(list(ConsentRecord.objects.order_by("pk").values()), agreed)
        self.assertEqual(User.objects.filter(email__contains="sample@").count(), 0)
        self.assertNotIn("sample@", str([session.get_decoded() for session in Session.objects.all()]))

    def test_email_google_does_not_vouch_for_is_not_saved(self):
        for claims in UNOWNED:
            with self.subTest(claims):
                # 로그인은 고유 번호로 확인했으므로 그대로 된다. 저장된 주소는 인증만 풀린다.
                self.assertGoesTo(self.visit(GoogleBrowser(), **claims), "/my")
                self.assertEmail("sample@example.com", verified=False)
                self.visit(GoogleBrowser())
                self.assertEmail("sample@example.com")
        self.assertEqual(ConsentRecord.objects.filter(user=self.member).count(), 2)

    def test_changing_to_an_email_someone_else_uses_does_not_join_accounts(self):
        User.objects.filter(pk=self.user.pk).update(email="same@example.com")
        other = self.join(GoogleBrowser(), uid="g-2", email="same@example.com")
        self.visit(self.phone, email="same@example.com")
        self.assertEmail("same@example.com")
        self.assertEqual(self.phone.get("/auth/session").json()["user"]["id"], str(self.member.pk))
        self.assertEqual(User.objects.filter(email="same@example.com").count(), 3)
        self.assertEqual(SocialAccount.objects.get(uid="g-2").user, other)

    def test_refused_login_does_not_change_the_email(self):
        User.objects.filter(pk=self.member.pk).update(is_active=False)
        for claims in [{"email": "new@example.com"}, *UNOWNED]:
            self.assertGoesTo(self.visit(GoogleBrowser(), **claims), FAILED)
            self.assertEmail("sample@example.com")

    def test_email_and_login_are_saved_together(self):
        self.phone.client.raise_request_exception = False
        with patch("accounts.google.EmailAddress.objects.create", side_effect=OSError):
            self.assertEqual(self.visit(self.phone, email="new@example.com").status_code, 500)
        self.assertEmail("sample@example.com")
        self.assertEqual(UserSession.objects.filter(user=self.member).count(), 1)

    def test_new_terms_are_asked_again(self):
        add_version("terms", "v2", days=0)
        self.visit(self.phone)
        self.assertEqual(self.phone.get("/auth/session").json()["requiredConsents"], ["terms"])
        self.assertError(self.phone.get("/me/dashboard"), 403, "CONSENT_REQUIRED", {"kinds": ["terms"]})

    def test_leaving_member_can_only_see_and_cancel(self):
        DeletionRequest.objects.create(
            user=self.member, requested_at=timezone.now(), scheduled_at=timezone.now() + timedelta(days=7)
        )
        self.assertGoesTo(self.visit(self.phone), "/my")
        self.assertTrue(self.phone.get("/auth/session").json()["deletionPending"])
        self.assertError(self.phone.get("/me/dashboard"), 403, "ACCOUNT_DELETION_PENDING")
        self.assertEqual(self.phone.send("post", "/me/deletion/cancel").status_code, 200)
        self.assertEqual(self.phone.get("/me/dashboard").status_code, 200)

    def test_accounts_that_cannot_log_in(self):
        for change in [
            {"is_active": False},  # 삭제가 시작되면 꺼진다.
            {"is_staff": True},
            {"is_superuser": True},
            {"member_type": "student"},
        ]:
            with self.subTest(change):
                User.objects.filter(pk=self.member.pk).update(
                    **{"is_active": True, "is_staff": False, "is_superuser": False, "member_type": "general", **change}
                )
                phone = GoogleBrowser()
                self.assertGoesTo(self.visit(phone), FAILED)
                self.assertEqual(phone.get("/auth/session").status_code, 401)
                self.assertEqual(phone.pending(), SIGNED_OFF)  # 새로 가입시키지도 않는다.

    def test_blocked_while_google_answers(self):
        real = self.google.request

        def slow(*args, **kwargs):
            User.objects.filter(pk=self.member.pk).update(is_active=False)
            return real(*args, **kwargs)

        with patch.object(self.google, "request", slow):
            self.assertGoesTo(self.visit(self.phone), FAILED)

    def test_password_login_is_closed(self):
        self.assertError(self.phone.login(username=self.member.username), 401, "INVALID_CREDENTIALS")


@USE_EMAIL
class EmailCodeTests(GoogleTestCase):
    def setUp(self):
        super().setUp()
        self.member = self.join()

    def ask(self, browser=None):
        return (browser or self.browser).send("post", "/me/deletion/email-code")

    def enter(self, code, browser=None):
        return (browser or self.browser).send("post", "/me/deletion/reauth", {"code": code})

    def read_code(self):
        return next(word.strip("입니다.") for word in mail.outbox[-1].body.split() if word[:6].isdigit())

    def wrong(self):
        return "000000" if self.read_code() != "000000" else "000001"

    def make_older(self, **delta):
        for row in DeletionCode.objects.all():
            row.created_at -= timedelta(**delta)
            row.expires_at -= timedelta(**delta)
            row.save()

    def test_send_and_confirm(self):
        response = self.ask()
        self.assertEqual(response.status_code, 202)
        body = response.json()
        self.assertEqual(body["maskedEmail"], "s***@example.com")
        [message] = mail.outbox
        self.assertEqual(message.to, ["sample@example.com"])
        self.assertNotIn("Sample Name", message.subject + message.body)
        code = self.read_code()
        self.assertRegex(code, r"\A[0-9]{6}\Z")
        self.assertNotIn(code, str(DeletionCode.objects.values()) + response.content.decode())
        response = self.enter(code)
        self.assertEqual((response.status_code, response.json()["reauthenticated"]), (200, True))
        self.assertError(self.enter(code), 401, "INVALID_CREDENTIALS")  # 한 번만
        self.assertEqual(self.browser.send("post", "/me/deletion").status_code, 202)
        self.assertEqual(self.browser.get("/auth/session").status_code, 401)

    def test_code_alone_is_needed(self):
        self.assertError(self.browser.send("post", "/me/deletion"), 403, "REAUTH_REQUIRED")
        self.assertError(self.enter("123456"), 401, "INVALID_CREDENTIALS")  # 받은 적이 없음
        for data in [{}, {"password": "x"}, {"code": "12345"}, {"code": 123456.5}, {"code": "１２３４５６"}]:
            response = self.browser.send("post", "/me/deletion/reauth", data)
            self.assertError(response, 400, "VALIDATION_ERROR", {"code": "invalid" if "code" in data else "required"})

    def test_other_device_and_other_member(self):
        self.ask()
        code = self.read_code()
        phone = GoogleBrowser()
        self.visit(phone)
        other = GoogleBrowser()
        self.join(other, uid="g-2")
        for browser in [phone, other]:
            self.assertError(self.enter(code, browser), 401, "INVALID_CREDENTIALS")
        self.assertEqual(self.enter(code).status_code, 200)
        self.assertError(phone.send("post", "/me/deletion"), 403, "REAUTH_REQUIRED")

    def test_five_minutes(self):
        self.ask()
        self.make_older(minutes=4, seconds=50)
        self.assertEqual(self.enter(self.read_code()).status_code, 200)
        self.ask()
        self.make_older(minutes=5)
        self.assertError(self.enter(self.read_code()), 401, "INVALID_CREDENTIALS")

    def test_new_code_ends_the_old_one(self):
        self.ask()
        old = self.read_code()
        self.assertBlocked(self.ask(), 60)
        self.make_older(seconds=60)
        with patch("accounts.deletion_code.secrets.randbelow", return_value=(int(old) + 1) % 1_000_000):
            self.assertEqual(self.ask().status_code, 202)
        self.assertError(self.enter(old), 401, "INVALID_CREDENTIALS")
        self.assertEqual(self.enter(self.read_code()).status_code, 200)

    def test_five_wrong_codes_need_a_new_one(self):
        self.ask()
        for _ in range(5):
            self.assertError(self.enter(self.wrong()), 401, "INVALID_CREDENTIALS")
        self.assertError(self.enter(self.read_code()), 429, "RATE_LIMITED")
        self.make_older(seconds=60)
        self.ask()
        self.assertEqual(self.enter(self.read_code()).status_code, 200)

    def test_send_limits(self):
        for _ in range(5):
            self.assertEqual(self.ask().status_code, 202)
            self.make_older(seconds=61)
        self.assertEqual(self.ask().status_code, 429)
        self.make_older(hours=1)
        for _ in range(5):
            self.assertEqual(self.ask().status_code, 202)
            self.make_older(minutes=13)
        phone = GoogleBrowser()
        self.visit(phone)  # 다시 로그인해도 이어서 센다.
        self.assertGreater(int(self.ask(phone)["Retry-After"]), 20 * 3600)
        self.make_older(days=1)
        self.assertEqual(self.ask().status_code, 202)
        self.assertEqual(len(mail.outbox), 11)

    def test_wrong_codes_in_a_day(self):
        for _ in range(3):
            self.ask()
            for _ in range(5):
                self.enter(self.wrong())
            self.make_older(minutes=15)
        self.assertEqual(self.ask().status_code, 429)
        phone = GoogleBrowser()
        self.visit(phone)
        response = self.enter("123456", phone)
        self.assertError(response, 429, "RATE_LIMITED")
        self.assertGreater(int(response["Retry-After"]), 20 * 3600)

    def test_only_a_verified_address(self):
        EmailAddress.objects.update(verified=False)
        self.assertError(self.ask(), 409, "INVALID_STATE")
        self.browser.send("post", "/auth/logout")
        self.browser.login()
        self.assertError(self.ask(), 409, "INVALID_STATE")  # UP 회원
        self.assertEqual((len(mail.outbox), DeletionCode.objects.count()), (0, 0))

    def change_email(self, email="new@example.com"):
        phone = GoogleBrowser()
        self.assertGoesTo(self.visit(phone, email=email), "/my")
        return phone

    def test_changing_the_email_ends_the_code(self):
        self.ask()
        code = self.read_code()
        self.change_email()
        self.assertError(self.enter(code), 401, "INVALID_CREDENTIALS")
        self.change_email("sample@example.com")  # 되돌려도 살아나지 않는다.
        self.assertError(self.enter(code), 401, "INVALID_CREDENTIALS")
        self.assertBlocked(self.ask(), 60)  # 발송 횟수는 그대로다.
        self.make_older(seconds=60)
        self.change_email()
        self.ask()
        self.assertEqual(mail.outbox[-1].to, ["new@example.com"])
        self.assertEqual(self.enter(self.read_code()).status_code, 200)

    def test_changing_the_email_ends_the_identity_check(self):
        self.ask()
        self.enter(self.read_code())
        self.change_email()
        self.assertError(self.browser.send("post", "/me/deletion"), 403, "REAUTH_REQUIRED")
        self.change_email("sample@example.com")
        self.assertError(self.browser.send("post", "/me/deletion"), 403, "REAUTH_REQUIRED")
        self.assertFalse(DeletionRequest.objects.exists())

    def test_no_code_while_google_does_not_vouch_for_the_email(self):
        """예전 주소의 주인이 바뀌었을 수 있으므로 보낸 코드, 본인 확인, 새 발송을 모두 막는다."""
        for claims in UNOWNED:
            with self.subTest(claims):
                DeletionCode.objects.all().delete()
                self.ask()
                code = self.read_code()
                self.visit(GoogleBrowser(), **claims)
                sent = len(mail.outbox)
                self.assertError(self.enter(code), 401, "INVALID_CREDENTIALS")
                self.make_older(seconds=60)
                self.assertError(self.ask(), 409, "INVALID_STATE")
                self.assertEqual(len(mail.outbox), sent)
                self.assertEqual(self.browser.get("/auth/session").status_code, 200)

                # 보증된 주소로 다시 로그인하면 새 코드부터 쓸 수 있다.
                self.change_email("sample@example.com")
                self.assertError(self.enter(code), 401, "INVALID_CREDENTIALS")
                self.assertEqual(self.ask().status_code, 202)
                self.assertEqual(self.enter(self.read_code()).status_code, 200)

                # 본인 확인을 끝낸 뒤에 바뀌어도 탈퇴를 요청할 수 없다.
                self.visit(GoogleBrowser(), **claims)
                self.assertError(self.browser.send("post", "/me/deletion"), 403, "REAUTH_REQUIRED")
                self.change_email("sample@example.com")
        self.assertFalse(DeletionRequest.objects.exists())

    def test_logging_in_with_the_same_email_keeps_the_code(self):
        self.ask()
        self.change_email("sample@example.com")
        self.assertEqual(self.enter(self.read_code()).status_code, 200)
        self.change_email("sample@example.com")
        self.assertEqual(self.browser.send("post", "/me/deletion").status_code, 202)

    def test_address_cannot_be_chosen(self):
        data = {"email": "other@example.com", "to": "other@example.com"}
        self.browser.send("post", "/me/deletion/email-code", data)
        self.assertEqual(mail.outbox[0].to, ["sample@example.com"])

    def test_refuses_when_email_is_not_set_up(self):
        cases = [{"EMAIL_SENDER": ""}, {"EMAIL_SENDER": "console", "DEBUG": False, "APP_ENV": "production"}, {"EMAIL_SENDER": "ses"}]
        for case in cases:
            with self.subTest(case), self.settings(**case):
                self.assertError(self.ask(), 503, "TEMPORARILY_UNAVAILABLE")
                self.assertEqual([item.id for item in check_email(None)], ["accounts.W004"])
        self.assertEqual((len(mail.outbox), DeletionCode.objects.count()), (0, 0))

    def test_send_failure(self):
        sent = []

        def fail(email, code, language):
            sent.append(code)
            raise OSError(f"{email} {code}")

        with patch("accounts.mailer.send_deletion_code", fail), self.assertLogs("accounts.views") as logs:
            self.assertError(self.ask(), 503, "TEMPORARILY_UNAVAILABLE")
        self.assertNotIn("sample@", str(logs.output))
        self.assertNotIn(sent[0], str(logs.output))
        self.assertError(self.enter(sent[0]), 401, "INVALID_CREDENTIALS")
        self.assertBlocked(self.ask(), 60)  # 실패한 것도 센다.

    def test_every_language(self):
        for language, word in [("en", "code"), ("ko", "코드"), ("zh", "验证码")]:
            mailer.send_deletion_code("a@example.com", "012345", language)
            self.assertIn(word, mail.outbox[-1].subject)
            self.assertIn("012345", mail.outbox[-1].body)

    def test_account_changes_while_confirming(self):
        """번호를 확인하기 직전에 로그아웃되거나 막히면 거절하고, 코드도 쓰지 않는다."""
        self.ask()
        code = self.read_code()
        real = auth.lock_request

        def lock(view):
            User.objects.filter(pk=self.member.pk).update(is_active=False)
            return real(view)

        with patch("accounts.auth.lock_request", lock):
            self.assertError(self.enter(code), 401, "AUTH_REQUIRED")
        self.assertIsNone(DeletionCode.objects.get().used_at)


@USE_EMAIL
@USE_GOOGLE
@FAST_HASH
class RaceTests(TransactionTestCase):
    """여러 요청이 정말 동시에 온 경우"""

    visit, choose_account = GoogleTestCase.visit, GoogleTestCase.choose_account
    join, assertGoesTo = GoogleTestCase.join, GoogleTestCase.assertGoesTo

    def setUp(self):
        for kind in consents.Kind.values:
            add_version(kind)
        self.google = FakeGoogle()
        patcher = patch("requests.Session.request", lambda _, *args, **kwargs: self.google.request(*args, **kwargs))
        patcher.start()
        self.addCleanup(patcher.stop)

    def together(self, *jobs):
        barrier = Barrier(len(jobs))

        def run(job):
            try:
                barrier.wait()
                return job()
            finally:
                connection.close()

        with ThreadPoolExecutor(len(jobs)) as pool:
            return sorted(future.result().status_code for future in [pool.submit(run, job) for job in jobs])

    def copy(self, browser):
        copy = GoogleBrowser()
        copy.get("/auth/csrf")
        copy.client.cookies["sessionid"] = browser.key
        return copy

    def test_starting_together_is_still_counted(self):
        """동시에 눌러도 정한 횟수보다 많은 세션이 생기지 않는다."""
        now = timezone.now()
        key = login_limits.make_key("google", "203.0.113.1")
        LoginAttempt.objects.bulk_create(LoginAttempt(id_key=key, ip_key=key, created_at=now) for _ in range(27))
        self.assertEqual(self.together(*[lambda: GoogleBrowser().start()] * 8), [302] * 8)
        self.assertEqual((Session.objects.count(), LoginAttempt.objects.count()), (3, 30))

    def test_signing_up_twice_makes_one_member(self):
        one, two = GoogleBrowser(), GoogleBrowser()
        self.visit(one)
        self.visit(two)
        # 같은 브라우저에서 두 번 누른 것과, 다른 기기에서 같은 Google 계정으로 가입하는 것
        copy = self.copy(one)
        first, *others = self.together(one.agree, copy.agree, two.agree)
        self.assertEqual(first, 201)
        # 먼저 끝난 가입이 세션을 바꿔서, 기다리던 같은 브라우저의 요청은 401이 될 수도 있다.
        self.assertLessEqual(set(others), {401, 409})
        self.assertEqual((User.objects.count(), SocialAccount.objects.count(), ConsentRecord.objects.count()), (1, 1, 2))

    def test_code_is_sent_and_used_once(self):
        browser = GoogleBrowser()
        self.join(browser)
        ask = lambda: self.copy(browser).send("post", "/me/deletion/email-code")  # noqa: E731
        self.assertEqual(self.together(ask, ask, ask), [202, 429, 429])
        self.assertEqual(len(mail.outbox), 1)
        code = EmailCodeTests.read_code(self)
        use = lambda: self.copy(browser).send("post", "/me/deletion/reauth", {"code": code})  # noqa: E731
        self.assertEqual(self.together(use, use, use), [200, 401, 401])

    def test_guessing_together_is_still_counted(self):
        browser = GoogleBrowser()
        self.join(browser)
        browser.send("post", "/me/deletion/email-code")
        wrong = EmailCodeTests.wrong(self)
        guess = lambda: self.copy(browser).send("post", "/me/deletion/reauth", {"code": wrong})  # noqa: E731
        self.assertEqual(self.together(*[guess] * 8), [401] * 5 + [429] * 3)

    def callback(self, browser, **claims):
        """Google에서 돌아오는 마지막 요청만 남겨 둔다. 다른 요청과 동시에 보내려고 나눴다."""
        start = browser.start()
        now = int(time.time())
        claims = {
            "iss": "https://accounts.google.com", "aud": "client-1", "sub": "g-1", "iat": now, "exp": now + 3600,
            "nonce": parse_qs(urlsplit(start["Location"]).query)["nonce"][0], "email_verified": True,
            "hd": "example.com", **claims,
        }  # fmt: skip
        return start, claims

    def prepare(self, *emails, uid="g-1"):
        """emails마다 같은 회원으로 로그인하기 직전인 브라우저를 만들고, 마지막 요청들을 돌려준다.

        naver.com이면 Google이 주인을 보증하지 않는 이메일이다.
        """
        jobs, googles, real = [], {}, self.google.request
        for email in emails:
            browser = GoogleBrowser()
            start, claims = self.callback(browser, sub=uid, email=email)
            if email.endswith("@naver.com"):
                del claims["hd"]
            code = f"code-{len(jobs)}"
            googles[code] = FakeGoogle()
            googles[code].claims = claims
            jobs.append(lambda b=browser, s=start, c=code: b.come_back(s, code=c))

        def request(method, url, **kwargs):
            google = googles.get(kwargs["data"]["code"])
            return google.request(method, url, **kwargs) if google else real(method, url, **kwargs)

        self.google.request = request
        return jobs

    def assertOneEmail(self, *allowed, uid="g-1"):
        user = SocialAccount.objects.get(uid=uid).user
        [row] = EmailAddress.objects.filter(user=user)
        self.assertEqual((row.email, row.verified), (user.email, True))
        self.assertIn(user.email, allowed)

    def test_logging_in_together_with_different_emails(self):
        self.join(GoogleBrowser())
        emails = ["a@example.com", "b@example.com", "a@example.com", "sample@example.com"]
        self.assertEqual(self.together(*self.prepare(*emails)), [302] * 4)
        self.assertOneEmail(*emails)
        self.assertEqual(UserSession.objects.count(), 5)

    def test_logging_in_together_with_and_without_an_owned_email(self):
        """마지막에 처리된 로그인대로 남는다. 주소만 바뀌고 인증은 풀리는 등 섞이지 않는다."""
        browser = GoogleBrowser()
        self.join(browser)
        for _ in range(4):
            mail.outbox.clear()
            DeletionCode.objects.all().delete()
            jobs = self.prepare("b@example.com", "a@naver.com")
            self.assertEqual(self.together(*jobs), [302, 302])
            user = SocialAccount.objects.get().user
            [row] = EmailAddress.objects.filter(user=user)
            self.assertEqual(row.email, user.email)
            self.assertIn(user.email, ["sample@example.com", "b@example.com"])
            asked = browser.send("post", "/me/deletion/email-code").status_code
            self.assertEqual(asked, 202 if row.verified else 409)
            self.assertEqual([message.to for message in mail.outbox], [["b@example.com"]] if row.verified else [])

    def test_changing_the_email_while_asking_for_deletion(self):
        """탈퇴가 먼저면 접수되고, 이메일이 먼저 바뀌면 본인 확인부터 다시 한다. 섞이지 않는다."""
        seen = set()
        for email in ["new@example.com", "a@naver.com"]:
            for first in ["login", "deletion", "together"]:
                with self.subTest(email, first=first):
                    uid = f"{email}-{first}"
                    browser = GoogleBrowser()
                    member = self.join(browser, uid=uid)
                    browser.send("post", "/me/deletion/email-code")
                    browser.send("post", "/me/deletion/reauth", {"code": self.read_code()})
                    [change] = self.prepare(email, uid=uid)

                    def ask(_browser=browser, _wait=0.3 if first == "login" else 0):
                        time.sleep(_wait)
                        return _browser.send("post", "/me/deletion")

                    def log_in(_change=change, _wait=0.3 if first == "deletion" else 0):
                        time.sleep(_wait)
                        return _change()

                    results = self.together(ask, log_in)
                    requested = DeletionRequest.objects.filter(user=member).exists()
                    self.assertEqual(results, sorted([202 if requested else 403, 302]))
                    [row] = EmailAddress.objects.filter(user=member)
                    owned = email == "new@example.com"
                    self.assertEqual((row.email, row.verified), (email if owned else "sample@example.com", owned))
                    seen.add((email, first, requested))
        for email in ["new@example.com", "a@naver.com"]:
            self.assertLessEqual({(email, "login", False), (email, "deletion", True)}, seen)

    def test_changing_the_email_while_a_code_is_sent(self):
        """코드를 만드는 요청과 겹쳐도, 예전 주소로 간 코드는 쓸 수 없다."""
        for number in range(8):
            email = ["new@example.com", "a@naver.com"][number % 2]
            mail.outbox.clear()
            browser = GoogleBrowser()
            self.join(browser, uid=f"g-{number}")
            [change] = self.prepare(email, uid=f"g-{number}")
            results = self.together(lambda b=browser: b.send("post", "/me/deletion/email-code"), change)
            with self.subTest(number=number, email=email, results=results):
                if not mail.outbox:  # 인증이 먼저 풀려 보내지 않음
                    self.assertEqual((results, email), ([302, 409], "a@naver.com"))
                    continue
                self.assertEqual(results, [202, 302])
                [message] = mail.outbox
                response = browser.send("post", "/me/deletion/reauth", {"code": self.read_code()})
                self.assertEqual(response.status_code, 200 if message.to == ["new@example.com"] else 401)

    def test_email_change_waits_for_a_request_that_locked_first(self):
        """이메일을 바꾸는 로그인은 회원 줄을 기다린다. 기다리는 동안 막힌 회원이면 바꾸지 않는다."""
        self.join(GoogleBrowser())
        [change] = self.prepare("new@example.com")
        locked = Barrier(2)

        def block():
            with transaction.atomic():
                user = User.objects.select_for_update().get()
                locked.wait(5)
                time.sleep(0.3)
                user.is_active = False
                user.save()
            return HttpResponse(status=200)

        def log_in():
            locked.wait(5)
            return change()

        self.assertEqual(self.together(block, log_in), [200, 302])
        self.assertOneEmail("sample@example.com")
        self.assertEqual(UserSession.objects.count(), 1)

    read_code = EmailCodeTests.read_code
