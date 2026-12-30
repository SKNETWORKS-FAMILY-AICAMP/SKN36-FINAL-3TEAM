import io
import json
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from accounts import consents
from accounts.test_consents import add_version


URL = "/api/v1/chat"


def model_reply(content, kind="output_text"):
    key = "text" if kind == "output_text" else "refusal"
    return io.BytesIO(json.dumps({
        "output": [
            {"type": "reasoning", "summary": []},
            {"type": "message", "content": [{"type": kind, key: content}]},
        ],
        "usage": {"input_tokens": 120, "output_tokens": 30},
    }).encode("utf-8"))


@override_settings(DEBUG=True, MEMBER_CHAT_RETRIEVAL=False, OPENAI_API_KEY="test-key", OPENAI_CHAT_MODEL="test-model")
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

    @patch("contents.member_chat.generate_answer", return_value="합성 자료에 준비 확인 항목이 있습니다.")
    def test_supported_question_returns_server_source(self, generate):
        self.client.force_login(self.member)
        response = self.ask("헌드레드 준비")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "answer": "합성 자료에 준비 확인 항목이 있습니다.",
            "sources": ["샘플 자료 · Hundreds · 준비 · p. 1"],
        })
        generate.assert_called_once()

    @patch("contents.member_chat.generate_answer")
    def test_no_evidence_skips_model(self, generate):
        self.client.force_login(self.member)
        response = self.ask("오늘 날씨는 어떻게 되나요?")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sources"], [])
        self.assertEqual(response.json()["code"], "NO_EVIDENCE")
        generate.assert_not_called()

    @patch("contents.member_chat.build_opener")
    def test_model_failure_has_distinct_error(self, opener):
        opener.return_value.open.side_effect = URLError("offline")
        self.client.force_login(self.member)
        response = self.ask("헌드레드 준비")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "TEMPORARILY_UNAVAILABLE")

    @patch("contents.member_chat.build_opener")
    def test_malformed_model_json_returns_service_unavailable(self, opener):
        self.client.force_login(self.member)
        opener.return_value.open.return_value.__enter__.return_value = model_reply('{"status":"answered","answer":')
        response = self.ask("헌드레드 준비")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "TEMPORARILY_UNAVAILABLE")

    @patch("contents.member_chat.build_opener")
    def test_model_answer_missing_returns_service_unavailable(self, opener):
        self.client.force_login(self.member)
        opener.return_value.open.return_value.__enter__.return_value = model_reply('{"status":"answered"}')
        response = self.ask("헌드레드 준비")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "TEMPORARILY_UNAVAILABLE")

    @patch("contents.member_chat.build_opener")
    def test_refused_request_hides_key_and_reason(self, opener):
        self.client.force_login(self.member)
        for status in (401, 429, 500):
            body = io.BytesIO(b'{"error": {"message": "Incorrect API key provided: test-key"}}')
            opener.return_value.open.side_effect = HTTPError("https://example.com", status, "error", {}, body)
            with self.subTest(status=status), self.assertLogs("contents.member_chat", "WARNING") as logs:
                response = self.ask("헌드레드 준비")
                self.assertEqual(response.status_code, 503)
                self.assertNotIn("test-key", response.content.decode("utf-8") + "".join(logs.output))

    @override_settings(OPENAI_API_KEY="")
    @patch("contents.member_chat.build_opener")
    def test_missing_key_skips_request(self, opener):
        self.client.force_login(self.member)
        with self.assertLogs("contents.member_chat", "WARNING"):
            self.assertEqual(self.ask("헌드레드 준비").status_code, 503)
        opener.assert_not_called()

    @patch("contents.member_chat.build_opener")
    def test_model_refusal_returns_no_evidence(self, opener):
        opener.return_value.open.return_value.__enter__.return_value = model_reply("No.", kind="refusal")
        self.client.force_login(self.member)
        self.assertEqual(self.ask("헌드레드 준비").json()["code"], "NO_EVIDENCE")

    @patch("contents.member_chat.build_opener")
    def test_usage_log_has_no_question_or_answer(self, opener):
        opener.return_value.open.return_value.__enter__.return_value = model_reply(
            '{"status":"answered","answer":"합성 답변"}'
        )
        self.client.force_login(self.member)
        with self.assertLogs("contents.chat_usage", "INFO") as logs:
            self.assertEqual(self.ask("헌드레드 준비").json()["answer"], "합성 답변")
        self.assertIn("model=test-model input_tokens=120 output_tokens=30", logs.output[0])
        self.assertNotIn("헌드레드", logs.output[0])
        self.assertNotIn("합성 답변", logs.output[0])

    @override_settings(DEBUG=False)
    @patch("contents.member_chat.generate_answer")
    def test_production_does_not_use_demo(self, generate):
        self.client.force_login(self.member)
        response = self.client.post(
            URL, {"question": "헌드레드 준비"}, content_type="application/json", secure=True
        )
        self.assertEqual(response.status_code, 503)
        generate.assert_not_called()

    @override_settings(DEBUG=False, MEMBER_CHAT_RETRIEVAL=True)
    @patch("contents.chat_retrieval.catalog_session")
    @patch("contents.member_chat.build_opener")
    def test_production_returns_neo4j_sources_and_links(self, opener, catalog):
        link = {"motionId": "test-motion", "name": "Synthetic movement"}
        session = catalog.return_value.__enter__.return_value
        session.run.return_value = [
            {"textbook": "Synthetic notes", "page": 2, "excerpt": "Approved excerpt.", "link": link},
            {"textbook": "Synthetic notes", "page": 2, "excerpt": "Another excerpt.", "link": link},
        ]
        opener.return_value.open.return_value.__enter__.return_value = model_reply(json.dumps({
            "status": "answered", "answer": "The synthetic notes describe a check.", "sources": ["fake"],
        }))
        self.client.force_login(self.member)
        response = self.client.post(
            URL, {"question": "Synthetic check"}, content_type="application/json", secure=True
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "answer": "The synthetic notes describe a check.",
            "sources": ["Synthetic notes · p. 2"],
            "motionLinks": [link],
        })
        request = opener.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.openai.com/v1/responses")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
        body = json.loads(request.data)
        self.assertEqual((body["model"], body["store"]), ("test-model", False))
        self.assertNotIn("UP-CHAT-001", request.data.decode("utf-8"))
        prompt = json.loads(body["input"][1]["content"])
        self.assertEqual(prompt, {
            "question": "Synthetic check",
            "excerpts": ["Approved excerpt.", "Another excerpt."],
        })
        self.assertEqual(session.run.call_args.kwargs["words"], " synthetic check ")

    @override_settings(MEMBER_CHAT_RETRIEVAL=True)
    @patch("contents.chat_retrieval.catalog_session")
    @patch("contents.member_chat.build_opener")
    def test_empty_neo4j_results_skip_model(self, opener, catalog):
        catalog.return_value.__enter__.return_value.run.return_value = []
        self.client.force_login(self.member)
        response = self.ask("Hundreds setup")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sources"], [])
        self.assertEqual(response.json()["code"], "NO_EVIDENCE")
        opener.assert_not_called()

    @override_settings(MEMBER_CHAT_RETRIEVAL=True, NEO4J_URI="")
    @patch("contents.member_chat.build_opener")
    def test_unavailable_neo4j_skips_model(self, opener):
        self.client.force_login(self.member)
        response = self.ask("Hundreds setup")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "TEMPORARILY_UNAVAILABLE")
        opener.assert_not_called()

    @override_settings(MEMBER_CHAT_RETRIEVAL=True)
    @patch("contents.member_chat.retrieve_member_evidence")
    @patch("contents.member_chat.build_opener")
    def test_retrieved_excerpt_cannot_answer_question(self, opener, retrieve):
        retrieve.return_value = (
            ["This movement is called Sample movement."],
            ["Synthetic notes · p. 2"],
            [{"motionId": "test-motion", "name": "Sample movement"}],
        )
        opener.return_value.open.return_value.__enter__.return_value = model_reply(
            '{"status":"insufficient_evidence"}'
        )

        self.client.force_login(self.member)
        response = self.ask("How many times should I repeat Sample movement?")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json().get("code"), "NO_EVIDENCE")
        self.assertEqual(response.json()["sources"], [])
        self.assertNotIn("motionLinks", response.json())
