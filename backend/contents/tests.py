"""콘텐츠 목록·상세 응답과 접근 권한."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from accounts import consents
from accounts.test_consents import add_version
from contents.models import Faq


CONTENTS_URL = "/api/v1/contents"
FOOTWORK_URL = f"{CONTENTS_URL}/reformer-001"


@override_settings(
    DEBUG=True, CONTENT_DEMO_SOURCE=False, NEO4J_URI="", NEO4J_USER="", NEO4J_PASSWORD=""
)
class ContentApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for kind in consents.Kind.values:
            add_version(kind, days=-400)
        cls.member = get_user_model().objects.create_user(
            "UP-TEST-001", member_type="student"
        )
        consents.save_consents(
            cls.member, "en", {kind: "v1" for kind in consents.Kind.values}
        )
        cls.member_without_consent = get_user_model().objects.create_user(
            "UP-TEST-002", member_type="student"
        )

    def test_list_returns_footwork(self):
        self.client.force_login(self.member)
        response = self.client.get(CONTENTS_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "items": [
                    {
                        "motionId": "reformer-001",
                        "name": "Footwork (Parallel Heels)",
                        "apparatus": "reformer",
                    }
                ],
                "page": 1,
                "pageSize": 20,
                "total": 1,
            },
        )

    def test_keyword_search_filters_before_pagination(self):
        self.client.force_login(self.member)
        for keyword, total in (("  PARALLEL  ", 1), ("reformer-001", 1), ("missing", 0)):
            with self.subTest(keyword=keyword):
                response = self.client.get(CONTENTS_URL, {"q": keyword})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["total"], total)
                self.assertEqual(
                    [item["motionId"] for item in response.json()["items"]],
                    ["reformer-001"] if total else [],
                )

    def test_detail_returns_same_motion_without_video(self):
        self.client.force_login(self.member)
        response = self.client.get(FOOTWORK_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "motionId": "reformer-001",
                "name": "Footwork (Parallel Heels)",
                "apparatus": "reformer",
                "videoUrl": None,
            },
        )

    @override_settings(CONTENT_DEMO_SOURCE=True)
    def test_detail_returns_demo_source_for_same_motion(self):
        self.client.force_login(self.member)
        response = self.client.get(FOOTWORK_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["motionId"], "reformer-001")
        self.assertEqual(response.json()["source"], {
            "title": "Synthetic Reformer Manual",
            "edition": "Demo v1",
            "pageStart": 3,
            "pageEnd": 4,
        })
        self.assertNotIn("source", self.client.get(CONTENTS_URL).json()["items"][0])

    def test_unknown_motion_is_not_found(self):
        self.client.force_login(self.member)
        response = self.client.get(f"{CONTENTS_URL}/reformer-999")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "NOT_FOUND")

    @override_settings(NEO4J_URI="bolt://unused")
    def test_uses_catalog_for_list_search_and_detail(self):
        self.client.force_login(self.member)
        motion = {"motionId": "mat-001", "name": "Mat Demo", "apparatus": "mat"}
        catalog_page = {"items": [motion], "page": 2, "pageSize": 1, "total": 2}
        with patch("contents.member_catalog.list_published", return_value=catalog_page) as read:
            result = self.client.get(CONTENTS_URL, {"q": "Demo", "page": 2, "pageSize": 1})
        self.assertEqual(result.json(), catalog_page)
        read.assert_called_once_with(2, 1, "Demo")

        media_detail = {
            **motion, "videoUrl": "https://example.com/demo.mp4",
            "captionsUrl": "https://example.com/demo.vtt", "englishScript": "Sample transcript.",
            "source": {"title": "Synthetic notes", "edition": "Demo", "pageStart": 7, "pageEnd": 7},
        }
        with patch("contents.member_catalog.get_published", return_value=media_detail) as read:
            result = self.client.get(f"{CONTENTS_URL}/mat-001")
        self.assertEqual(result.json(), media_detail)
        read.assert_called_once_with("mat-001")

        with patch("contents.member_catalog.get_published", return_value=None):
            result = self.client.get(FOOTWORK_URL)
        self.assertEqual(result.status_code, 404)

    @override_settings(NEO4J_URI="bolt://unused")
    def test_incomplete_catalog_returns_503_without_demo_data(self):
        self.client.force_login(self.member)
        self.assert_access_error(503, "TEMPORARILY_UNAVAILABLE")

    @override_settings(DEBUG=False, SECURE_SSL_REDIRECT=False)
    def test_production_without_catalog_returns_503(self):
        self.client.force_login(self.member)
        self.assert_access_error(503, "TEMPORARILY_UNAVAILABLE")

    def test_login_is_required(self):
        self.assert_access_error(401, "AUTH_REQUIRED")

    def test_consent_is_required(self):
        self.client.force_login(self.member_without_consent)
        self.assert_access_error(403, "CONSENT_REQUIRED")

    def assert_access_error(self, status, code):
        for path in (CONTENTS_URL, FOOTWORK_URL):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json()["code"], code)


class FaqApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for kind in consents.Kind.values:
            add_version(kind, days=-400)
        cls.member = get_user_model().objects.create_user(
            "UP-FAQ-001", member_type="student", language="ko"
        )
        consents.save_consents(
            cls.member, "ko", {kind: "v1" for kind in consents.Kind.values}
        )
        cls.faq = Faq.objects.create(
            question_en="English question", answer_en="English answer",
            question_ko="한국어 질문", answer_ko="한국어 답변",
        )

    def test_default_language_and_english_fallback(self):
        self.client.force_login(self.member)
        for params, question, answer in (
            ({}, "한국어 질문", "한국어 답변"),
            ({"language": "zh"}, "English question", "English answer"),
        ):
            with self.subTest(params=params):
                response = self.client.get("/api/v1/faqs", params)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["items"], [
                    {"id": str(self.faq.pk), "question": question, "answer": answer},
                ])

    def test_faq_requires_login_and_valid_language(self):
        self.assertEqual(self.client.get("/api/v1/faqs").status_code, 401)
        self.client.force_login(self.member)
        response = self.client.get("/api/v1/faqs", {"language": "xx"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "VALIDATION_ERROR")
