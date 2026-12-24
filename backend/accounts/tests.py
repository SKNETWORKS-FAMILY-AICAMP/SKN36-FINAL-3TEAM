import importlib
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, transaction
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import clear_url_caches

from config import urls

User = get_user_model()

# 실제 교재가 아니라 테스트용으로 직접 쓴 문장
SAMPLE_CORPUS = {
    "manual_title": "Sample Manual",
    "chunks": [
        {
            "motion_name": "Sample Stretch",
            "section": "Caution",
            "pdf_page": 7,
            "printed_page": 7,
            "text": "This is a sample sentence for tests.",
        }
    ],
}


class UserModelTests(TestCase):
    """회원 저장·조회와 DB 제약 검사"""

    def assertRejected(self, constraint, **fields):
        with self.assertRaises(IntegrityError) as caught, transaction.atomic():
            User.objects.create_user(**fields)
        self.assertIn(constraint, str(caught.exception))

    # ----- 저장과 조회 -----

    def test_uses_custom_user_table(self):
        tables = connection.introspection.table_names()
        self.assertIn("accounts_user", tables)
        self.assertNotIn("auth_user", tables)

    def test_save_and_load_student(self):
        User.objects.create_user(
            "UP-TEST-001", password="test-pass-1", member_type="student", language="zh"
        )
        user = User.objects.get(username="UP-TEST-001")
        self.assertEqual(user.member_type, "student")
        self.assertEqual(user.language, "zh")
        self.assertEqual(user.email, "")
        self.assertNotEqual(user.password, "test-pass-1")
        self.assertTrue(user.check_password("test-pass-1"))

    def test_language_defaults_to_english(self):
        user = User.objects.create_user("UP-TEST-001", member_type="student")
        self.assertEqual(user.language, "en")

    def test_members_may_have_no_email_or_same_email(self):
        User.objects.create_user("UP-TEST-001", member_type="student")
        User.objects.create_user("UP-TEST-002", member_type="student")
        User.objects.create_user(
            "UP-TEST-003", "same@example.com", member_type="student"
        )
        google = User.objects.create_user(
            "google_test", "same@example.com", member_type="general"
        )
        self.assertFalse(google.has_usable_password())
        self.assertEqual(User.objects.count(), 4)

    # ----- 저장이 거절되어야 하는 경우와 예외 -----

    def test_duplicate_username_is_rejected(self):
        User.objects.create_user("UP-TEST-001", member_type="student")
        self.assertRejected(
            "accounts_user_username_key", username="UP-TEST-001", member_type="student"
        )

    def test_invalid_member_type_is_rejected(self):
        # 관리자로 시험해야 member_type 필수 제약과 겹치지 않는다.
        self.assertRejected(
            "user_member_type_valid",
            username="admin",
            email="admin@example.com",
            is_staff=True,
            member_type="teacher",
        )

    def test_invalid_language_is_rejected(self):
        self.assertRejected(
            "user_language_valid",
            username="UP-TEST-001",
            member_type="student",
            language="ja",
        )

    def test_active_member_requires_member_type(self):
        self.assertRejected("user_member_type_required", username="UP-TEST-001")

    def test_admin_and_inactive_user_may_have_no_member_type(self):
        User.objects.create_superuser("admin", "admin@example.com", "test-pass-1")
        User.objects.create_user("deleted-user", is_active=False)
        self.assertEqual(User.objects.filter(member_type="").count(), 2)

    def test_removing_only_admin_role_is_rejected(self):
        admin = User.objects.create_superuser("admin", "admin@example.com")
        admin.is_staff = False
        with self.assertRaises(IntegrityError) as caught, transaction.atomic():
            admin.save()
        self.assertIn("user_member_type_required", str(caught.exception))

    def test_reactivating_user_without_member_type_is_rejected(self):
        user = User.objects.create_user("deleted-user", is_active=False)
        user.is_active = True
        with self.assertRaises(IntegrityError) as caught, transaction.atomic():
            user.save()
        self.assertIn("user_member_type_required", str(caught.exception))

    def test_admin_requires_email(self):
        self.assertRejected(
            "user_staff_email_required", username="admin", is_staff=True
        )

    def test_admin_email_is_unique_ignoring_case(self):
        User.objects.create_superuser("admin1", "admin@example.com")
        self.assertRejected(
            "user_staff_email_unique",
            username="admin2",
            email="ADMIN@example.com",
            is_staff=True,
        )


class DevelopmentOnlyUrlTests(SimpleTestCase):
    """테스트 챗봇은 개발 환경에서만 열리고, Django 기본 관리자 페이지는 어디서도 열리지 않는다."""

    def tearDown(self):
        self.reload_urls()

    def reload_urls(self):
        importlib.reload(urls)
        clear_url_caches()

    def post_chat(self, question="Hi", corpus=None):
        """실제 교재 파일이 있어도 쓰지 않고, corpus를 임시 파일로 만들어 검색한다."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "chunks.json"
            if corpus is not None:
                path.write_text(json.dumps(corpus), encoding="utf-8")
            with patch("contents.reformer_search.CORPUS_PATH", path):
                return Client().post(
                    "/api/chat/", {"question": question}, content_type="application/json"
                )

    @override_settings(DEBUG=True)
    def test_open_in_development(self):
        self.reload_urls()
        response = self.post_chat("Sample Stretch caution", SAMPLE_CORPUS)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "answer": "Caution\nThis is a sample sentence for tests.",
                "sources": ["Sample Manual · Sample Stretch · Caution · p. 7"],
            },
        )

    @override_settings(DEBUG=True)
    def test_default_admin_page_is_closed_in_development_too(self):
        """OTP를 거치지 않고 들어갈 수 있는 Django 기본 관리자 페이지는 열지 않는다."""
        self.reload_urls()
        self.assertEqual(Client().get("/admin/").status_code, 404)
        self.assertEqual(Client().get("/admin/login/").status_code, 404)

    @override_settings(DEBUG=True)
    def test_chat_without_search_data(self):
        self.reload_urls()
        response = self.post_chat()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(set(response.json()), {"error"})

    @override_settings(DEBUG=False)
    def test_chat_is_closed_in_production(self):
        self.reload_urls()
        response = self.post_chat("Sample Stretch caution", SAMPLE_CORPUS)
        self.assertEqual(response.status_code, 404)

    @override_settings(DEBUG=False)
    def test_admin_is_closed_in_production(self):
        self.reload_urls()
        self.assertEqual(Client().get("/admin/").status_code, 404)
        self.assertEqual(Client().get("/admin/login/").status_code, 404)

    @override_settings(DEBUG=False)
    def test_health_stays_open_in_production(self):
        self.reload_urls()
        self.assertEqual(Client().get("/api/health/").status_code, 200)
