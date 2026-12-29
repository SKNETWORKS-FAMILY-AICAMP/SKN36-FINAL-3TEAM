"""AWS SES 발송 (accounts/ses.py). 실제 AWS에는 연결하지 않는다."""

import json
from io import StringIO
from unittest.mock import patch

from botocore.awsrequest import AWSResponse
from botocore.exceptions import ConnectTimeoutError, NoCredentialsError, ReadTimeoutError
from django.core import mail
from django.core.mail import EmailMessage, get_connection
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings

from accounts import mailer, ses
from accounts.checks import check_email
from accounts.models import DeletionCode
from accounts.test_google import PRODUCTION, USE_GOOGLE, GoogleTestCase
from accounts.test_login import FAST_HASH
from config.logs import ALLOWED_TEXTS

SENDER = "no-reply@example.com"
MEMBER = "sample@example.com"  # test_google.py의 회원
BACKEND = "accounts.ses.EmailBackend"


# 개발인지 운영인지 알 수 없는 설정. 받는 사람을 어떻게 적어도 보내지 않아야 한다.
UNCLEAR = [
    *({**PRODUCTION, "APP_ENV": value} for value in ["", "prod", "Production", " production", "production,dev", "*"]),
    {"APP_ENV": ""},  # 개발 서버인데 표시를 빠뜨림
    {**PRODUCTION, "TEST_DATA_HOST": "db.example.com"},  # 개발 서버인데 운영이라고 적음
    {**PRODUCTION, "TEST_DATA_DB": "dev"},
    {**PRODUCTION, "DEBUG": True},
]


def use_ses(*recipients, **settings):
    """공용 개발 서버와 같은 설정"""
    values = {
        "EMAIL_SENDER": "ses", "EMAIL_BACKEND": BACKEND, "DEFAULT_FROM_EMAIL": SENDER, "DEBUG": False, "APP_ENV": "dev", "GOOGLE_ALLOWED_ACCOUNTS": [MEMBER],
        "EMAIL_ALLOWED_RECIPIENTS": list(recipients), "TEST_DATA_HOST": "db.example.com", "TEST_DATA_DB": "dev",
    }  # fmt: skip
    return override_settings(**{**values, **settings})


class FakeSes:
    """SES의 주소를 대신한다. 요청에 서명하고 답을 읽는 것은 진짜 boto3가 한다."""

    def __init__(self, test):
        self.sent, self.answer = [], (200, {"MessageId": "1"})
        keys = {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "SECRET-KEY", "AWS_SESSION_TOKEN": "SECRET-TOKEN"}
        for patcher in [
            patch.dict("os.environ", keys),
            patch("botocore.httpsession.URLLib3Session.send", lambda _, request: self.reply(request)),
        ]:
            patcher.start()
            test.addCleanup(patcher.stop)
        ses.get_client.cache_clear()
        test.addCleanup(ses.get_client.cache_clear)

    def reply(self, request):
        self.sent.append(request)
        if isinstance(self.answer, Exception):
            raise self.answer
        status, body = self.answer
        headers = {"Content-Type": "application/json"}
        if status != 200:
            headers["x-amzn-ErrorType"] = body["code"]
        response = AWSResponse(request.url, status, headers, None)
        response._content = json.dumps(body).encode()
        return response


# (SES의 답, 우리가 나눈 종류)
FAILURES = [
    ((403, {"code": "AccessDeniedException", "message": f"SECRET {MEMBER}"}), ses.EmailDenied),
    ((403, {"code": "UnrecognizedClientException"}), ses.EmailDenied),
    ((403, {"code": "ExpiredTokenException"}), ses.EmailDenied),
    (NoCredentialsError(), ses.EmailDenied),
    ((400, {"code": "MessageRejected", "message": f"Email address is not verified. {MEMBER}"}), ses.EmailRefused),
    ((400, {"code": "MailFromDomainNotVerifiedException"}), ses.EmailRefused),
    ((400, {"code": "AccountSuspendedException"}), ses.EmailRefused),
    ((400, {"code": "SendingPausedException"}), ses.EmailRefused),
    ((400, {"code": "BadRequestException"}), ses.EmailRefused),
    ((400, {"code": "LimitExceededException"}), ses.EmailUnavailable),
    ((429, {"code": "TooManyRequestsException"}), ses.EmailUnavailable),
    ((500, {"code": "InternalFailure"}), ses.EmailUnavailable),
    ((503, {"code": "ServiceUnavailable"}), ses.EmailUnavailable),
    (ConnectTimeoutError(endpoint_url="SECRET"), ses.EmailUnavailable),
    (ReadTimeoutError(endpoint_url="SECRET"), ses.EmailUnavailable),
]


class SendTests(SimpleTestCase):
    def setUp(self):
        self.ses = FakeSes(self)

    def send(self, *to, **values):
        EmailMessage("제목", "내용", SENDER, list(to), connection=get_connection(BACKEND), **values).send()

    @use_ses(MEMBER)
    def test_request_to_sydney(self):
        self.send(MEMBER)
        [request] = self.ses.sent
        self.assertEqual(request.url, "https://email.ap-southeast-2.amazonaws.com/v2/email/outbound-emails")
        self.assertEqual(
            json.loads(request.body),
            {
                "FromEmailAddress": SENDER,
                "Destination": {"ToAddresses": [MEMBER]},
                "Content": {
                    "Simple": {
                        "Subject": {"Data": "제목", "Charset": "UTF-8"},
                        "Body": {"Text": {"Data": "내용", "Charset": "UTF-8"}},
                    }
                },
            },
        )

    @use_ses(MEMBER)
    def test_failures(self):
        """한 번만 보내고, 오류에는 주소와 AWS가 보낸 문구가 남지 않는다."""
        for answer, kind in FAILURES:
            with self.subTest(str(answer)):
                self.ses.answer, self.ses.sent = answer, []
                with self.assertRaises(kind) as caught:
                    self.send(MEMBER)
                self.assertEqual(len(self.ses.sent), 1)
                self.assertEqual(str(caught.exception), "")
                self.assertTrue(caught.exception.__suppress_context__)

    def test_only_listed_recipients(self):
        everyone = PRODUCTION
        for recipients, settings, to, allowed in [
            ([MEMBER], {}, [MEMBER], True),
            (["Sample@Example.com"], {}, [MEMBER], True),
            ([MEMBER], {}, ["other@example.com"], False),
            ([MEMBER], {}, [MEMBER, "other@example.com"], False),
            ([MEMBER], {}, ["x" + MEMBER], False),
            ([], {}, [MEMBER], False),
            (["*"], {}, [MEMBER], False),
            (["*"], {**everyone, "APP_ENV": "dev"}, [MEMBER], False),  # 테스트 데이터 설정을 빠뜨린 개발 서버
            (["*", "other@example.com"], everyone, [MEMBER], False),
            (["*@example.com"], everyone, [MEMBER], False),
            ([], everyone, [MEMBER], False),
            (["*"], everyone, [MEMBER], True),
        ]:
            with self.subTest(recipients=recipients, to=to, **settings), use_ses(*recipients, **settings):
                self.ses.sent = []
                if allowed:
                    self.send(*to)
                else:
                    with self.assertRaises(ses.RecipientNotAllowed):
                        self.send(*to)
                self.assertEqual(len(self.ses.sent), int(allowed))

    def test_nothing_is_sent_unless_the_environment_is_clear(self):
        for settings in UNCLEAR:
            for recipient in ["*", MEMBER]:
                with self.subTest(recipient, **settings), use_ses(recipient, **settings):
                    with self.assertRaises(ses.EnvironmentUnclear):
                        self.send(MEMBER)
                    with self.assertRaises(ses.EnvironmentUnclear):
                        call_command("sendtestemail", MEMBER, stdout=StringIO())
                    self.assertFalse(ses.can_send_to(MEMBER))
                    self.assertFalse(mailer.is_ready())
        self.assertEqual(self.ses.sent, [])

    @use_ses(MEMBER)
    def test_nothing_is_dropped_silently(self):
        for values in [{"cc": ["other@example.com"]}, {"bcc": ["other@example.com"]}, {"attachments": [("a", "b")]}]:
            with self.subTest(values), self.assertRaises(NotImplementedError):
                self.send(MEMBER, **values)
        self.assertEqual(self.ses.sent, [])

    @use_ses(MEMBER)
    def test_other_commands_have_the_same_limit(self):
        """테스트가 바꿔 둔 발송 방법 대신, 서버와 같은 방법으로 Django의 명령을 실행한다."""
        call_command("sendtestemail", MEMBER, stdout=StringIO())
        with self.assertRaises(ses.RecipientNotAllowed):
            call_command("sendtestemail", "other@example.com", stdout=StringIO())
        self.assertEqual(len(self.ses.sent), 1)

    def test_ready_only_with_sender_and_recipients(self):
        for recipients, settings, ready in [
            ([MEMBER], {}, True),
            ([MEMBER], {"DEFAULT_FROM_EMAIL": ""}, False),
            ([], {}, False),
            (["*"], {}, False),  # 개발 서버
            (["*"], PRODUCTION, True),
            (["*"], {**PRODUCTION, "APP_ENV": ""}, False),
            ([MEMBER], {"APP_ENV": ""}, False),
        ]:
            with self.subTest(recipients=recipients, **settings), use_ses(*recipients, **settings):
                self.assertEqual(mailer.is_ready(), ready)
                self.assertEqual([item.id for item in check_email(None)], [] if ready else ["accounts.W004"])


@USE_GOOGLE
@FAST_HASH
class DeletionCodeTests(GoogleTestCase):
    """탈퇴 코드 API가 SES로 보낼 때"""

    def setUp(self):
        super().setUp()
        self.join()
        self.ses = FakeSes(self)

    def ask(self):
        return self.browser.send("post", "/me/deletion/email-code")

    def enter(self, code):
        return self.browser.send("post", "/me/deletion/reauth", {"code": code})

    def read_code(self):
        text = json.loads(self.ses.sent[-1].body)["Content"]["Simple"]["Body"]["Text"]["Data"]
        return next(word[:6] for word in text.split() if word[:6].isdigit())

    @use_ses(MEMBER)
    def test_send_confirm_and_ask_for_deletion(self):
        self.assertEqual(self.ask().status_code, 202)
        self.assertBlocked(self.ask(), 60)  # 다시 눌러도 한 통만 간다.
        self.assertEqual(len(self.ses.sent), 1)
        self.assertEqual(self.enter(self.read_code()).status_code, 200)
        self.assertEqual(self.browser.send("post", "/me/deletion").status_code, 202)

    @use_ses(MEMBER)
    def test_every_failure_is_503_and_the_code_cannot_be_used(self):
        for answer, kind in FAILURES:
            with self.subTest(str(answer)):
                DeletionCode.objects.all().delete()  # 발송 횟수를 처음부터 센다.
                self.ses.answer = answer
                with self.assertLogs("accounts") as logs:
                    response = self.ask()
                self.assertError(response, 503, "TEMPORARILY_UNAVAILABLE")
                code = self.read_code()
                self.assertError(self.enter(code), 401, "INVALID_CREDENTIALS")
                self.assertIn(kind.__name__, str(logs.output))
                for secret in ["SECRET", MEMBER, code]:
                    self.assertNotIn(secret, str(logs.output) + response.content.decode())

    def test_unclear_environment_makes_no_code(self):
        for settings in UNCLEAR:
            with self.subTest(**settings), use_ses("*", **settings):
                self.assertError(self.ask(), 401, "AUTH_REQUIRED")  # Google 회원의 로그인도 함께 막힌다.
        self.assertEqual((self.ses.sent, DeletionCode.objects.count(), mail.outbox), ([], 0, []))

    def test_member_outside_the_list_gets_nothing(self):
        """개발 서버에 실제 회원이 가입해도 메일이 가지 않고, 발송 횟수에도 들어가지 않는다."""
        with use_ses("tester@example.com"), self.assertLogs("accounts") as logs:
            for _ in range(2):
                self.assertError(self.ask(), 503, "TEMPORARILY_UNAVAILABLE")
        self.assertEqual((self.ses.sent, DeletionCode.objects.count(), mail.outbox), ([], 0, []))
        self.assertIn(logs.records[0].msg, ALLOWED_TEXTS)
        self.assertNotIn(MEMBER, str(logs.output))
