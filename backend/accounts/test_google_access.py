"""공용 개발 서버에서 허용한 Google 계정만 가입하고 로그인하는지. 실제 Google에는 연결하지 않는다."""

from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount
from allauth.usersessions.models import UserSession
from django.contrib.sessions.models import Session
from django.test import override_settings

from accounts.checks import check_google_access
from accounts.models import User
from accounts.test_google import FAILED, PRODUCTION, SIGNED_OFF, GoogleBrowser, GoogleTestCase
from accounts.test_login import FAST_HASH
from config.logs import ALLOWED_TEXTS

MEMBER = "sample@example.com"
OTHER = "other@example.com"


def use_dev(*accounts, **settings):
    values = {"APP_ENV": "dev", "GOOGLE_ALLOWED_ACCOUNTS": list(accounts), "TEST_DATA_HOST": "db.example.com"}
    return override_settings(**{**values, **settings})


# 아무도 쓸 수 없어야 하는 설정
BROKEN = [
    ([], {}),
    (["*"], {}),
    (["example.com"], {}),
    (["*@example.com"], {}),
    ([MEMBER, "wrong"], {}),  # 하나라도 틀리면 모두 막는다.
    ([f"{MEMBER} {OTHER}"], {}),  # 쉼표를 빠뜨림
    ([MEMBER], {"APP_ENV": ""}),
    ([MEMBER], {"APP_ENV": "Dev"}),
    ([MEMBER], {"APP_ENV": "production"}),  # 개발 서버인데 운영이라고 적음
]


@FAST_HASH
class GoogleAccessTests(GoogleTestCase):
    def assertNothingSaved(self):
        self.assertFalse(User.objects.filter(member_type=User.MemberType.GENERAL).exists())
        self.assertEqual((SocialAccount.objects.count(), EmailAddress.objects.count()), (0, 0))
        for session in Session.objects.all():
            self.assertNotIn(OTHER, str(session.get_decoded()))
            self.assertNotIn("Sample Name", str(session.get_decoded()))

    def assertRefused(self, logs):
        for record in logs.records:
            self.assertIn(record.msg, ALLOWED_TEXTS)
            self.assertNotIn("@", record.getMessage())

    @use_dev("Sample@Example.com", "tester@example.com")
    def test_listed_account_joins_and_comes_back(self):
        self.join()
        self.assertEqual(self.browser.get("/auth/session").status_code, 200)
        self.assertGoesTo(self.visit(GoogleBrowser()), "/my")
        self.assertEqual(User.objects.filter(member_type=User.MemberType.GENERAL).count(), 1)

    @use_dev(MEMBER)
    def test_other_account_leaves_nothing(self):
        for claims in [
            {"email": OTHER},
            {"email": "x" + MEMBER},
            {"email": MEMBER + ".au"},
            {"email": None},
            {"email_verified": False},  # 목록에 있어도 주인을 확인할 수 없으면 거절한다.
            {"hd": None},
        ]:
            with self.subTest(claims), self.assertLogs("accounts") as logs:
                self.assertGoesTo(self.visit(**claims), FAILED)
            self.assertRefused(logs)
            self.assertEqual(self.browser.pending(), SIGNED_OFF)
            self.assertNothingSaved()

    def test_broken_settings_let_nobody_in(self):
        for accounts, settings in BROKEN:
            with self.subTest(accounts, **settings), use_dev(*accounts, **settings):
                with self.assertLogs("accounts") as logs:
                    self.assertGoesTo(self.browser.start(), FAILED)
                self.assertRefused(logs)
                self.assertEqual([item.id for item in check_google_access(None)], ["accounts.W006"])
        self.assertEqual(self.google.calls, [])
        self.assertNothingSaved()

    def test_settings_changed_while_at_google(self):
        """Google 화면에 있는 동안 목록이 바뀌어도, 돌아왔을 때 다시 확인한다."""
        for accounts, settings in [([OTHER], {}), *BROKEN]:
            with self.subTest(accounts, **settings):
                with use_dev(MEMBER):
                    start = self.browser.start()
                self.choose_account(start)
                with use_dev(*accounts, **settings), self.assertLogs("accounts") as logs:
                    self.assertGoesTo(self.browser.come_back(start), FAILED)
                self.assertRefused(logs)
                self.assertNothingSaved()

    def test_removed_while_joining(self):
        with use_dev(MEMBER):
            self.assertGoesTo(self.visit(), "/signup/terms")
        with use_dev(OTHER):
            self.assertError(self.browser.agree(), 409, "INVALID_STATE")
            self.assertEqual(self.browser.pending(), SIGNED_OFF)
            self.assertNothingSaved()
        with use_dev(MEMBER):  # 다시 허용해도 예전 가입 대기는 남아 있지 않다.
            self.assertEqual(self.browser.pending(), SIGNED_OFF)

    def test_removed_member_is_logged_out_and_keeps_the_records(self):
        with use_dev(MEMBER):
            self.join()
            member = User.objects.get(member_type=User.MemberType.GENERAL)
        for accounts, settings in [([OTHER], {}), *BROKEN]:
            with self.subTest(accounts, **settings):
                browser = GoogleBrowser()
                with use_dev(MEMBER):
                    self.assertGoesTo(self.visit(browser), "/my")
                with use_dev(*accounts, **settings):
                    self.assertError(browser.get("/me/consents"), 401, "AUTH_REQUIRED")
                with use_dev(MEMBER):  # 다시 허용해도 예전 로그인은 되살아나지 않는다.
                    self.assertError(browser.get("/me/consents"), 401, "AUTH_REQUIRED")
                self.assertEqual(UserSession.objects.filter(user=member).count(), 1)  # 가입한 기기만 남는다.
        with use_dev(OTHER), self.assertLogs("accounts"):
            self.assertGoesTo(self.visit(GoogleBrowser()), FAILED)  # 이미 가입한 회원도 로그인할 때 확인한다.
        member.refresh_from_db()
        self.assertEqual((member.is_active, member.email), (True, MEMBER))
        with use_dev(MEMBER):
            self.assertGoesTo(self.visit(GoogleBrowser()), "/my")

    @use_dev(MEMBER)
    def test_member_who_changed_to_an_unlisted_address(self):
        self.join()
        with self.assertLogs("accounts"):
            self.assertGoesTo(self.visit(GoogleBrowser(), email=OTHER), FAILED)
        self.assertFalse(User.objects.filter(email=OTHER).exists())

    def test_up_member_is_not_affected(self):
        self.browser.login()
        for accounts, settings in BROKEN:
            with self.subTest(accounts, **settings), use_dev(*accounts, **settings):
                self.assertEqual(self.browser.get("/auth/session").json()["user"]["loginMethod"], "up")

    def test_local_and_production_ignore_the_list(self):
        for number, settings in enumerate([PRODUCTION, {"APP_ENV": "", "DEBUG": True, "TEST_DATA_DB": "dev"}]):
            for accounts in [[], [OTHER], ["wrong"]]:
                with self.subTest(accounts, **settings), use_dev(*accounts, **settings):
                    self.join(GoogleBrowser(), uid=f"{number}-{accounts}")
                    self.assertEqual(check_google_access(None), [])
