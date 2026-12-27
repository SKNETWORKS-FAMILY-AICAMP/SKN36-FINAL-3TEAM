from unittest.mock import patch
from urllib.error import URLError

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from accounts import consents
from accounts.test_consents import add_version


URL = "/api/v1/chat"


@override_settings(DEBUG=True)
class MemberChatTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for kind in consents.Kind.values:
            add_version(kind, days=-400)
        cls.member = get_user_model().objects.create_user("UP-CHAT-001", member_type="student")
        cls.unagreed = get_user_model().objects.create_user("UP-CHAT-002", member_type="student")
        consents.save_consents(cls.member, "en", {kind: "v1" for kind in consents.Kind.values})

    def ask(self, question):
        return self.client.post(URL, {"question": question}, content_type="application/json")

    def test_requires_login_and_consent(self):
        self.assertEqual(self.ask("헌드레드 준비").json()["code"], "AUTH_REQUIRED")
        self.client.force_login(self.unagreed)
        self.assertEqual(self.ask("헌드레드 준비").json()["code"], "CONSENT_REQUIRED")

    def test_invalid_question_is_rejected(self):
        self.client.force_login(self.member)
        for question in ("   ", "a" * 101):
            with self.subTest(question=question):
                response = self.ask(question)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["code"], "VALIDATION_ERROR")

    @patch("contents.member_chat.generate_local_answer", return_value="합성 자료에 준비 확인 항목이 있습니다.")
    def test_supported_question_returns_server_source(self, generate):
        self.client.force_login(self.member)
        response = self.ask("헌드레드 준비")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "answer": "합성 자료에 준비 확인 항목이 있습니다.",
            "sources": ["샘플 자료 · Hundreds · 준비 · p. 1"],
        })
        generate.assert_called_once()

    @patch("contents.member_chat.generate_local_answer")
    def test_no_evidence_skips_model(self, generate):
        self.client.force_login(self.member)
        response = self.ask("오늘 날씨는 어떻게 되나요?")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sources"], [])
        generate.assert_not_called()

    @patch("contents.member_chat.build_opener")
    def test_model_failure_has_distinct_error(self, opener):
        opener.return_value.open.side_effect = URLError("offline")
        self.client.force_login(self.member)
        response = self.ask("헌드레드 준비")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "TEMPORARILY_UNAVAILABLE")

    @override_settings(DEBUG=False)
    @patch("contents.member_chat.generate_local_answer")
    def test_production_does_not_use_demo(self, generate):
        self.client.force_login(self.member)
        response = self.client.post(
            URL, {"question": "헌드레드 준비"}, content_type="application/json", secure=True
        )
        self.assertEqual(response.status_code, 503)
        generate.assert_not_called()
