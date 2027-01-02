import io
import json
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from accounts import consents
from accounts.test_consents import add_version
from contents.chat_prompts import answer_prompt, rewrite_prompt
from contents.manual_samples import BOOKS
from contents.models import ManualDocument
from contents.test_manual_search import fake_embed, load


URL = "/api/v1/chat"
FOLD = {"motionId": "mat-001", "name": "Paper Fold", "apparatus": "mat"}
KITE = {"motionId": "mat-002", "name": "The Kite Turn", "apparatus": "mat"}
KITE2 = {"motionId": "mat-003", "name": "Kite Turn 2", "apparatus": "mat"}


def model_reply(content, kind="output_text"):
    key = "text" if kind == "output_text" else "refusal"
    return io.BytesIO(json.dumps({
        "output": [
            {"type": "reasoning", "summary": []},
            {"type": "message", "content": [{"type": kind, key: content}]},
        ],
        "usage": {"input_tokens": 120, "output_tokens": 30},
    }).encode("utf-8"))


@override_settings(MEMBER_CHAT_RETRIEVAL=True, OPENAI_API_KEY="test-key", OPENAI_CHAT_MODEL="test-model")
class MemberChatTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for kind in consents.Kind.values:
            add_version(kind, days=-400)
        cls.member = get_user_model().objects.create_user("UP-CHAT-001", member_type="student")
        cls.unagreed = get_user_model().objects.create_user("UP-CHAT-002", member_type="student")
        consents.save_consents(cls.member, "en", {kind: "v1" for kind in consents.Kind.values})
        load("mat", "reformer")

    def setUp(self):
        self.enterContext(patch.dict("contents.manual_parser.MANUALS", BOOKS))
        self.enterContext(patch("contents.manual_search.embed_texts", side_effect=fake_embed))
        self.open = self.enterContext(patch("contents.member_chat.build_opener")).return_value.open
        self.client.force_login(self.member)

    def ask(self, question="Question", *replies, **data):
        """replies는 AI 모델이 차례로 보내는 JSON. 첫 번째가 질문 바꾸기, 두 번째가 답변이다."""
        if replies:
            self.open.side_effect = [model_reply(json.dumps(reply)) for reply in replies]
        self.open.reset_mock()
        return self.client.post(
            URL, {"question": question, "manual": "mat", **data}, content_type="application/json")

    def sent(self, call):
        body = json.loads(self.open.call_args_list[call].args[0].data)
        return body["input"][0]["content"], json.loads(body["input"][1]["content"])

    def test_requires_login_and_consent(self):
        self.client.logout()
        self.assertEqual(self.ask().json()["code"], "AUTH_REQUIRED")
        self.client.force_login(self.unagreed)
        self.assertEqual(self.ask().json()["code"], "CONSENT_REQUIRED")

    def test_invalid_input_is_rejected(self):
        turn = {"question": "a", "answer": "b"}
        for wrong in (
            {"question": "   "}, {"question": "a" * 101}, {"manual": "tower"}, {"manual": ""}, {"motionId": "../x"},
            {"motionId": "a" * 65}, {"listedMotionIds": ["../x"]}, {"history": [turn] * 4},
            {"history": [{**turn, "answer": "a" * 2001}]},
        ):
            with self.subTest(wrong=wrong):
                response = self.ask(**{"question": "Sample", **wrong})
                self.assertEqual((response.status_code, response.json()["code"]), (400, "VALIDATION_ERROR"))

    def test_named_motion_is_answered_from_whole_document(self):
        response = self.ask(
            "페이퍼 폴드 몇 번 해?", {"query": "Paper Fold repetitions", "exercises": ["Paper Fold"], "intent": "detail"},
            {"answer": "두 번 하시면 돼요.", "used": ["mat-001", "made-up"], "sources": ["fake"]})
        self.assertEqual(response.json(), {
            "answer": "두 번 하시면 돼요.", "sources": ["Synthetic Mat Notes · p. 2–3"], "motionLinks": [FOLD]})
        request = self.open.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.openai.com/v1/responses")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
        body = json.loads(request.data)
        self.assertEqual((body["model"], body["store"]), ("test-model", False))
        self.assertNotIn("UP-CHAT-001", request.data.decode("utf-8"))
        instructions, message = self.sent(1)
        self.assertIn("MAT RULES", instructions)
        self.assertEqual(message["question"], "페이퍼 폴드 몇 번 해?")
        self.assertIn(
            '<document id="mat-001" manual="mat" title="Paper Fold" pages="2-3" role="main">', message["context"])
        self.assertIn("Movement &amp; Breathing", message["context"])
        self.assertEqual(message["context"].count("<document "), 1)

    def test_follow_up_sends_conversation(self):
        history = [{"question": "Fold?", "answer": "Yes."}]
        self.ask("그럼 두 번째 거는?", {"query": "Kite Turn 2", "exercises": ["Kite Turn 2"], "intent": "full"},
                 {"answer": "네.", "used": ["mat-003"]},
                 motionId="mat-001", listedMotionIds=["mat-002", "mat-003", "reformer-001"], history=history)
        self.assertEqual(self.sent(0)[1], {
            "current_exercise": "Paper Fold", "last_list": ["The Kite Turn", "Kite Turn 2"], "history": history,
            "message": "그럼 두 번째 거는?", "reply_language": "Korean"})
        self.assertEqual(self.sent(1)[1]["history"], history)

    def test_several_matches_are_chosen_by_member(self):
        plan = {"query": "Kite Turn 7", "exercises": ["Kite Turn 7"], "intent": "full"}
        response = self.ask("Kite Turn 7", plan)
        self.assertEqual(
            (response.json()["code"], response.json()["choices"]), ("CHOOSE_MOTION", [KITE, KITE2]))
        response = self.ask("Kite Turn 7", plan, {"answer": "Yes.", "used": ["mat-003"]}, motionId="mat-003")
        self.assertEqual(response.json()["motionLinks"], [KITE2])

    def test_series_name_is_narrowed_by_question(self):
        for plan in (
            {"query": "How many springs for Press B?", "exercises": ["Press"]},
            {"query": "How many springs?", "exercises": ["Press", "Press B"]},
        ):
            with self.subTest(plan):
                response = self.ask("스프링 몇 개야?", {**plan, "intent": "detail"},
                                    {"answer": "네.", "used": ["reformer-001"]}, manual="reformer")
                self.assertNotIn("code", response.json())
                self.assertIn('id="reformer-001"', self.sent(1)[1]["context"])
                self.assertNotIn('id="reformer-002"', self.sent(1)[1]["context"])
        # 앞에서 다른 Press를 이야기했어도 새로 말한 동작이 먼저다.
        self.ask("B는?", {"query": "Springs for Press B?", "exercises": ["Press"], "intent": "detail"},
                 {"answer": "네.", "used": []}, manual="reformer", motionId="reformer-002")
        self.assertIn('id="reformer-001"', self.sent(1)[1]["context"])
        response = self.ask("스프링?", {"query": "How many springs for Press?", "exercises": ["Press"]}, manual="reformer")
        self.assertEqual(response.json()["code"], "CHOOSE_MOTION")

    def test_mistake_in_series_is_searched_within_series(self):
        plan = {"query": "knee drops in Press", "exercises": ["Press"], "intent": "problem"}
        response = self.ask("프레스할 때 무릎이 떨어져요", plan, {"answer": "네.", "used": []}, manual="reformer")
        self.assertNotIn("code", response.json())
        context = self.sent(1)[1]["context"]
        self.assertIn('id="reformer-001"', context)
        self.assertIn('id="reformer-002"', context)
        self.assertNotIn("guide", context)

    def test_described_version_is_searched_within_series(self):
        # 동작을 설명했으면 어느 버전인지 되묻지 않고 시리즈 안에서 찾는다. AI의 판단에 맡기지 않는다.
        for query in ("How far does the knee travel in Press?", "Should the ribs turn with the torso during Press?"):
            with self.subTest(query):
                plan = {"query": query, "exercises": ["Press"], "intent": "detail"}
                response = self.ask("프레스에서?", plan, {"answer": "네.", "used": []}, manual="reformer")
                self.assertNotIn("code", response.json())
                context = self.sent(1)[1]["context"]
                self.assertIn('id="reformer-001"', context)
                self.assertIn('id="reformer-002"', context)
                self.assertNotIn("guide", context)
        for query in ("Breathing in Press", "Press precautions", "What are the English cues for Press?", "Press"):
            with self.subTest(query):
                plan = {"query": query, "exercises": ["Press"], "intent": "detail"}
                self.assertEqual(
                    self.ask("프레스 호흡은?", plan, manual="reformer").json()["code"], "CHOOSE_MOTION")

    def test_wrongly_guessed_name_keeps_search_result(self):
        # AI가 Paper Fold라고 짐작했지만 설명은 Kite Turn 2와 맞는다.
        plan = {"query": "the elbow sinks and the wrists need protecting", "exercises": ["Paper Fold"],
                "intent": "other"}
        response = self.ask("팔꿈치가 처지는 동작이 뭐였지?", plan, {"answer": "Kite Turn 2예요.", "used": ["mat-003"]})
        context = self.sent(1)[1]["context"]
        self.assertIn('id="mat-001" manual="mat" title="Paper Fold" pages="2-3" role="main"', context)
        self.assertIn('id="mat-003" manual="mat" title="Kite Turn 2" pages="6-7" role="candidate"', context)
        self.assertEqual(response.json()["motionLinks"], [KITE2])
        # 이름만 말한 질문과 이어서 묻는 질문은 그 동작만 넘긴다.
        for query, data in (("Breathing in Paper Fold", {}), (plan["query"], {"motionId": "mat-001"})):
            with self.subTest(query, **data):
                self.ask("음?", {**plan, "query": query}, {"answer": "네.", "used": []}, **data)
                self.assertNotIn("candidate", self.sent(1)[1]["context"])

    def test_broken_answer_is_asked_again(self):
        plan = {"query": "Paper Fold", "exercises": ["Paper Fold"], "intent": "detail"}
        for wrong in ("천천히 접게 하고,", "큐는 “문처럼 움직여요” (“Glide like a big window.”)예요."):
            with self.subTest(wrong):
                response = self.ask("큐?", plan, {"answer": wrong, "used": []},
                                    {"answer": "“문처럼 움직여요” (“Move like a door.”)", "used": ["mat-001"]})
                self.assertEqual(response.json()["answer"], "“문처럼 움직여요” (“Move like a door.”)")
                self.assertEqual(self.open.call_count, 3)

    def test_answer_that_fails_twice_is_not_shown(self):
        plan = {"query": "Paper Fold", "exercises": ["Paper Fold"], "intent": "detail"}
        cut = {"answer": "Paper Fold는 접고,", "used": ["mat-001"]}
        invented = {"answer": "“문처럼 움직여요” (“Glide like a big window.”)", "used": ["mat-001"]}
        foreign = {"answer": "Paper Fold는 접어요 ゆっくり.", "used": ["mat-001"]}
        for first, second in ((cut, cut), (cut, invented), (invented, foreign), (cut, {"answer": ""})):
            with self.subTest(first=first["answer"], second=second["answer"]):
                body = self.ask("큐?", plan, first, second).json()
                self.assertEqual((body["code"], body["sources"]), ("NO_EVIDENCE", []))
                self.assertNotIn("motionLinks", body)
                self.assertEqual(self.open.call_count, 3)

    def test_longer_second_answer_is_checked_too(self):
        plan = {"query": "Paper Fold", "exercises": ["Paper Fold"], "intent": "detail"}
        self.open.side_effect = [
            model_reply(json.dumps(plan)), model_reply('{"answer": "길게 이어지다가'),
            model_reply(json.dumps({"answer": "짧게 접고,", "used": ["mat-001"]}))]
        response = self.client.post(URL, {"question": "큐?", "manual": "mat"}, content_type="application/json")
        self.assertEqual(response.json()["code"], "NO_EVIDENCE")

    def test_motion_name_alone_is_not_evidence(self):
        answer = "교재에 그런 내용은 없어요. 가장 가까운 동작은 Paper Fold예요."
        response = self.ask("횟수?", {"query": "Paper Fold", "exercises": ["Paper Fold"], "intent": "detail"},
                            {"answer": answer, "used": []})
        self.assertEqual(response.json(), {"answer": answer, "sources": []})

    def test_english_answer_gives_the_cue_once(self):
        # 영어 답변에서는 괄호 안의 교재 원문만 남긴다. 다시 묻지 않는다.
        for cue in ("“문처럼 움직여요” (“Move like a door.”)", "“Glide like a wide door” (“Move like a door.”)"):
            with self.subTest(cue):
                response = self.ask("Cue for Paper Fold?",
                                    {"query": "Paper Fold", "exercises": ["Paper Fold"], "intent": "detail"},
                                    {"answer": f"Cue: {cue} Keep it small.", "used": ["mat-001"]})
                self.assertEqual(response.json()["answer"], "Cue: “Move like a door.” Keep it small.")
                self.assertEqual(self.open.call_count, 2)

    def test_same_question_gets_steady_answer(self):
        self.ask("큐?", {"query": "Paper Fold", "exercises": ["Paper Fold"], "intent": "detail"},
                 {"answer": "네.", "used": []})
        for call in self.open.call_args_list:
            self.assertEqual(json.loads(call.args[0].data)["temperature"], 0)

    def test_failed_second_try_does_not_show_first_answer(self):
        plan = {"query": "Paper Fold", "exercises": ["Paper Fold"], "intent": "detail"}
        first = {"answer": "문처럼 움직이게 해 주세요,", "used": ["mat-001"]}
        self.open.side_effect = [model_reply(json.dumps(plan)), model_reply(json.dumps(first)), TimeoutError()]
        response = self.client.post(URL, {"question": "큐?", "manual": "mat"}, content_type="application/json")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "TEMPORARILY_UNAVAILABLE")

    def test_answer_over_the_limit_is_asked_again(self):
        plan = {"query": "Paper Fold", "exercises": ["Paper Fold"], "intent": "detail"}
        good = {"answer": "짧게 접어요.", "used": ["mat-001"]}
        self.open.side_effect = [
            model_reply(json.dumps(plan)), model_reply('{"answer": "길게 이어지다가'), model_reply(json.dumps(good))]
        response = self.client.post(URL, {"question": "큐?", "manual": "mat"}, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["answer"], good["answer"])

    def test_missing_headrest_is_said_in_words(self):
        plan = {"query": "Press B", "exercises": ["Press B"], "intent": "detail"}
        for question, answer, shown in (
            ("세팅?", "Footbar 3, Headrest —예요.", "Footbar 3, Headrest 지정 없음이에요."),
            ("세팅?", "Headrest —(설정 없음)이며, 확인해 주세요.", "Headrest 지정 없음이며, 확인해 주세요."),
            ("Setup?", "Footbar 3, and Headrest — (no setting specified); check it.",
             "Footbar 3, and Headrest not specified; check it."),
            ("设置？", "Headrest —。", "Headrest 未指定。"),
            ("세팅?", "풋바 3, 헤드레스트 —(설정 지정 없음)이며, 확인해 주세요.", "풋바 3, 헤드레스트 지정 없음이며, 확인해 주세요."),
            ("세팅?", "헤드레스트 설정 없음(—)이에요.", "헤드레스트 설정 없음이에요."),
        ):
            with self.subTest(answer):
                response = self.ask(question, plan, {"answer": answer, "used": []}, manual="reformer")
                self.assertEqual(response.json()["answer"], shown)

    def test_korean_equipment_words_are_english_in_other_languages(self):
        plan = {"query": "Press B", "exercises": ["Press B"], "intent": "detail"}
        for question, answer, shown in (
            ("Setup?", "Paint the 풋바 blue and park the 캐리지.",
             "Paint the footbar blue and park the carriage."),
            ("设置？", "把풋바涂成蓝色。", "把footbar涂成蓝色。"),
            ("세팅?", "풋바를 파랗게 칠해요.", "풋바를 파랗게 칠해요."),
        ):
            with self.subTest(answer):
                self.open.reset_mock()
                response = self.ask(question, plan, {"answer": answer, "used": []}, manual="reformer")
                self.assertEqual(response.json()["answer"], shown)
                self.assertEqual(self.open.call_count, 2)

    def test_compared_versions_are_all_given(self):
        # 이름이 하나만 적혔거나 앞에서 하나를 골랐어도 비교할 동작을 모두 넘긴다.
        for data in ({}, {"motionId": "reformer-001"}):
            with self.subTest(data):
                response = self.ask(
                    "프레스 B랑 다른 버전 차이는?",
                    {"query": "Press B compared with the other Press", "exercises": ["Press"], "intent": "detail",
                     "compare": True}, {"answer": "네.", "used": []}, manual="reformer", **data)
                self.assertNotIn("code", response.json())
                context = self.sent(1)[1]["context"]
                self.assertIn('id="reformer-001"', context)
                self.assertIn('id="reformer-002"', context)
        # 이름이 정확히 맞는 동작이 하나뿐이면 비슷한 동작을 더 찾는다.
        self.ask("카이트 턴 2랑 그냥 카이트 턴 차이는?",
                 {"query": "Kite Turn 2 compared with the plain Kite Turn", "exercises": ["Kite Turn 2"],
                  "intent": "detail", "compare": True}, {"answer": "네.", "used": []})
        context = self.sent(1)[1]["context"]
        self.assertTrue(context.startswith('<context>\n<document id="mat-003"'))
        self.assertIn('id="mat-002"', context)

    def test_way_of_moving_in_list_question_is_searched(self):
        response = self.ask(
            "Which exercise trains the delta by turning the kite?",
            {"query": "delta exercises", "intent": "list", "filters": {"muscle": "delta"}},
            {"answer": "Yes.", "used": []})
        self.assertNotIn("code", response.json())
        response = self.ask(
            "종이를 번갈아 접으며 델타를 쓰는 운동은?",
            {"query": "Which exercise uses the delta while folding the paper?", "intent": "list", "filters": {"muscle": "delta"}},
            {"answer": "네.", "used": []})
        self.assertNotIn("code", response.json())

    def test_position_in_list_question_is_searched(self):
        # 자세는 목록 조건으로 고를 수 없다. 근육이 맞는 동작 안에서 자세가 맞는 동작을 찾는다.
        plan = {"query": "delta exercises while seated", "intent": "list", "filters": {"muscle": "delta"}}
        body = self.ask("앉아서 하는 델타 운동?", plan, {"answer": "네.", "used": []}).json()
        self.assertNotIn("code", body)
        context = self.sent(1)[1]["context"]
        self.assertIn('id="mat-001"', context)
        self.assertIn('id="mat-003"', context)
        self.assertNotIn('id="mat-002"', context)
        body = self.ask("앉아서 하는 운동?", {**plan, "filters": {}}, {"answer": "네.", "used": []}).json()
        self.assertNotIn("code", body)

    def test_condition_no_filter_can_hold_is_searched(self):
        # 조건을 목록으로 고를 수 없는데 전체 목록을 보여 주면 모두 조건에 맞는 것처럼 보인다.
        plan = {"query": "exercises that improve balance and coordination", "intent": "list", "filters": {"limit": 3}}
        body = self.ask("균형 감각에 좋은 동작?", plan, {"answer": "네.", "used": []}).json()
        self.assertNotIn("code", body)
        for query in ("What mat exercises are there?", "List all exercises in the manual", "all"):
            with self.subTest(query):
                body = self.ask("뭐 있어?", {"query": query, "intent": "list", "filters": {}}).json()
                self.assertEqual((body["code"], body["total"]), ("MOTION_LIST", 3))

    def test_answer_language_follows_question(self):
        plan = {"query": "Paper Fold", "exercises": ["Paper Fold"], "intent": "detail"}
        for question, language, wrong, right in (
            ("Breathing in Paper Fold?", "English", "숨을 쉬어요.", "Breathe in."),
            ("Paper Fold 호흡?", "Korean", "息を吸います。", "숨을 쉬어요."),
            ("Paper Fold 怎么呼吸？", "Chinese", "숨을 쉬어요.", "吸气。"),
        ):
            with self.subTest(language):
                response = self.ask(question, plan, {"answer": wrong, "used": []}, {"answer": right, "used": []})
                self.assertEqual(response.json()["answer"], right)
                self.assertEqual(self.sent(0)[1]["reply_language"], language)
                self.assertEqual(self.sent(1)[1]["reply_language"], language)
                self.assertEqual(self.open.call_count, 3)
        # 한국어 답변에 든 영어 큐와 이름은 다시 묻지 않는다.
        self.ask("호흡?", plan, {"answer": "Paper Fold는 “Breathe in.” 해 주세요.", "used": []})
        self.assertEqual(self.open.call_count, 2)

    def test_english_question_is_searched_as_written(self):
        plan = {"query": "Which exercise involves sinking?", "intent": "problem"}
        self.ask("The elbow sinks", plan, {"answer": "ok.", "used": []})
        self.assertEqual(self.sent(1)[1]["standalone_question"], "The elbow sinks")
        self.ask("And the elbow?", plan, {"answer": "ok.", "used": []}, history=[{"question": "a", "answer": "b"}])
        self.assertEqual(self.sent(1)[1]["standalone_question"], plan["query"])

    def test_easier_version_follows_link_in_manual(self):
        self.ask("더 쉬운 건?", {"query": "easier Kite Turn", "exercises": ["The Kite Turn"], "intent": "variation"},
                 {"answer": "Paper Fold요.", "used": ["mat-001"]})
        context = self.sent(1)[1]["context"]
        self.assertIn('<document id="mat-002" manual="mat" title="The Kite Turn" pages="4-5" role="main">', context)
        self.assertIn('<document id="mat-001" manual="mat" title="Paper Fold" pages="2-3" role="linked">', context)

    def test_similar_adds_other_motions(self):
        self.ask("similar", {"query": "like Paper Fold", "exercises": ["Paper Fold"], "intent": "similar"},
                 {"answer": "Try these.", "used": ["mat-003"]})
        self.assertEqual(self.sent(1)[1]["context"].count('role="linked"'), 2)

    def test_question_without_name_searches_only_chosen_manual(self):
        response = self.ask("팔꿈치가 처져요", {"query": "the elbow sinks", "exercises": [], "intent": "problem"},
                            {"answer": "잡아 주세요.", "used": ["mat-003"]})
        self.assertEqual(response.json()["motionLinks"], [KITE2])
        self.assertNotIn("reformer", self.sent(1)[1]["context"])

    @patch("contents.member_chat.EQUIPMENT_GUIDE", "reformer-guide-1")
    def test_equipment_question_adds_safety_guide(self):
        self.ask("스프링?", {"query": "Press B spring", "exercises": ["Press B"], "intent": "detail"},
                 {"answer": "R2+Y3요.", "used": ["reformer-001"]}, manual="reformer")
        instructions, message = self.sent(1)
        self.assertIn("REFORMER RULES", instructions)
        self.assertIn("Spring R2+Y3; Footbar 3; Headrest —", message["context"])
        self.assertIn('<document id="reformer-guide-1"', message["context"])

    def test_list_is_complete_and_skips_second_call(self):
        plan = {"query": "delta", "exercises": [], "intent": "list", "filters": {"muscle": "delta", "muscle_role": None}}
        response = self.ask("델타 전부", plan)
        self.assertEqual(response.json(), {
            "code": "MOTION_LIST", "answer": "Here are 2 of 2 exercises in the manual.",
            "sources": ["Synthetic Mat Notes · FIRST PART"], "motionLinks": [FOLD, KITE2], "total": 2})
        plan["filters"]["limit"] = 1
        body = self.ask("델타 1개", plan).json()
        self.assertEqual((body["motionLinks"], body["total"]), ([FOLD], 2))
        self.assertEqual(self.open.call_count, 1)
        # 여러 단원에 걸치면 단원을 늘어놓지 않고 교재 이름만 보낸다.
        ManualDocument.objects.filter(pk="mat-002").update(chapter="SECOND PART")
        body = self.ask("전부", {"query": "all", "intent": "list", "filters": {}}).json()
        self.assertEqual((body["sources"], body["total"]), (["Synthetic Mat Notes"], 3))
        # 이름에 든 말로 고른다. 낱말의 일부만 같으면 고르지 않는다.
        body = self.ask("페이퍼 동작?", {"query": "paper", "intent": "list", "filters": {"name": "paper"}}).json()
        self.assertEqual((body["motionLinks"], body["total"]), ([FOLD], 1))
        body = self.ask("?", {"query": "pap", "intent": "list", "filters": {"name": "pap"}},
                        {"answer": "ok.", "used": []}).json()
        self.assertNotIn("code", body)
        self.assertIn('"name"', rewrite_prompt("mat", []))

    def test_off_topic_and_clarification_skip_answer(self):
        self.assertEqual(self.ask("날씨?", {"intent": "off_topic"}).json()["code"], "OFF_TOPIC")
        response = self.ask("그거?", {"needs_clarification": True, "clarification_question": "어떤 동작이요?"})
        self.assertEqual(response.json(), {"code": "CLARIFY", "answer": "어떤 동작이요?", "sources": []})
        # 군말뿐인 질문을 상관없는 질문으로 잘못 나눠도, 되물을 말이 있으면 되묻는다.
        response = self.ask("음.. 그거 있잖아", {"intent": "off_topic", "needs_clarification": True,
                                          "clarification_question": "어떤 동작이요?"})
        self.assertEqual(response.json()["code"], "CLARIFY")
        self.assertEqual(self.open.call_count, 1)

    def test_medical_words_are_blocked_before_model(self):
        for question in ("무릎이 아파요", "허리 디스크 있는 회원도 돼요?", "임신 중인데 해도 돼?", "My knee hurts",
                         "Is this safe after surgery?", "I have a headache", "膝盖疼", "손목이 시큰거려요",
                         "어제 삐끗했대요", "고혈압 회원도 되나요?"):
            with self.subTest(question):
                response = self.ask(question)
                self.assertEqual(response.json()["code"], "MEDICAL")
                self.assertEqual(response.json()["sources"], [])
                self.open.assert_not_called()

    def test_symptoms_in_everyday_words_are_blocked(self):
        for question in (
            "무릎이 시려요", "어깨가 결려요", "목에 담이 왔어요", "출산한 지 세 달 됐어요", "제왕절개 했어요", "심장이 안 좋아요",
            "천식이 있어요", "두통이 있어요", "발목을 접질렀어요", "근육이 찢어졌대요", "종아리에 쥐가 나요", "연골이 닳았대요",
            "거북목 고치는 동작 있어요?", "일자목인데 괜찮아요?", "forward head posture", "회전근개 파열", "토할 것 같대요", "혈압이 높아요", "My client has asthma", "Her knee is swollen",
            "a torn rotator cuff", "slipped disc", "high blood pressure", "after a C-section", "Osteoporosis?", "扭伤了", "发麻",
        ):
            with self.subTest(question):
                self.assertEqual(self.ask(question).json()["code"], "MEDICAL")
                self.open.assert_not_called()

    def test_similar_looking_words_are_not_medical(self):
        for question in (
            "재활용 밴드를 써도 돼요?", "이리저리 움직여요", "다리를 저리로 보내요", "아파트에서 해도 돼요?", "몸이 기울어지러 갈 때",
            "풋워크 시리즈 알려줘", "어깨에 부담이 들어요", "therapy band exercise",
        ):
            with self.subTest(question):
                self.assertNotEqual(self.ask(question, {"intent": "off_topic"}).json()["code"], "MEDICAL")

    def test_teaching_words_are_not_medical(self):
        for question in ("무릎이 바깥으로 벌어져요", "허리가 매트에서 떠요", "Any tips for teaching or coaching it?",
                         "Can I use a medicine ball?",
                         "She is reaching too far"):
            with self.subTest(question):
                self.assertNotEqual(self.ask(question, {"intent": "off_topic"}).json()["code"], "MEDICAL")

    def test_model_can_mark_question_as_medical(self):
        response = self.ask("숨이 차고 답답하대요", {"query": "short of breath", "intent": "medical"})
        self.assertEqual(response.json()["code"], "MEDICAL")
        self.assertEqual(self.open.call_count, 1)

    def test_answer_outside_manual_has_no_source(self):
        response = self.ask("x", {"query": "tower", "exercises": ["Tower Pull"], "intent": "full"},
                            {"answer": "The manual does not cover it.", "used": []})
        self.assertEqual(response.json(), {"answer": "The manual does not cover it.", "sources": []})

    def test_unexpected_model_values_are_ignored(self):
        response = self.ask("Fold", {
            "query": 3, "exercises": [None, 7, "Paper Fold"], "intent": ["list"], "filters": "x",
            "needs_clarification": True, "clarification_question": None,
        }, {"answer": "Yes.", "used": [{}, "mat-001", "mat-001"]})
        self.assertEqual(response.json()["motionLinks"], [FOLD])
        self.assertEqual(self.ask("Fold", {}, {"answer": " "}).json()["code"], "NO_EVIDENCE")

    def test_model_failures_return_service_unavailable(self):
        self.open.side_effect = URLError("offline")
        self.assertEqual(self.ask().json()["code"], "TEMPORARILY_UNAVAILABLE")
        for content in ('{"query":', "[]"):
            self.open.side_effect = [model_reply(content)]
            with self.subTest(content=content):
                self.assertEqual(self.ask().status_code, 503)

    def test_refused_request_hides_key_and_reason(self):
        for status in (401, 429, 500):
            body = io.BytesIO(b'{"error": {"message": "Incorrect API key provided: test-key"}}')
            self.open.side_effect = HTTPError("https://example.com", status, "error", {}, body)
            with self.subTest(status=status), self.assertLogs("contents.member_chat", "WARNING") as logs:
                response = self.ask()
                self.assertEqual(response.status_code, 503)
                self.assertNotIn("test-key", response.content.decode("utf-8") + "".join(logs.output))

    def test_model_refusal_returns_no_evidence(self):
        self.open.side_effect = [model_reply("No.", kind="refusal") for _ in range(2)]
        self.assertEqual(self.ask().json()["code"], "NO_EVIDENCE")

    def test_usage_log_has_no_question_or_answer(self):
        with self.assertLogs("contents.chat_usage", "INFO") as logs:
            self.ask("비밀 질문", {"query": "secret"}, {"answer": "비밀 답변."})
        self.assertIn("model=test-model input_tokens=120 output_tokens=30", logs.output[0])
        self.assertNotRegex("".join(logs.output), "비밀|secret")

    def test_not_ready_skips_model(self):
        with override_settings(OPENAI_API_KEY=""):
            self.assertEqual(self.ask().status_code, 503)
        with override_settings(MEMBER_CHAT_RETRIEVAL=False):
            self.assertEqual(self.ask().status_code, 503)
        ManualDocument.objects.filter(manual="mat").delete()
        with self.assertLogs("contents.member_chat", "WARNING") as logs:
            self.assertEqual(self.ask().status_code, 503)
        self.assertIn("load_manuals", logs.output[0])
        self.open.assert_not_called()

    def test_prompts_keep_required_rules(self):
        self.assertIn("one of: FIRST, SECOND.", rewrite_prompt("mat", ["FIRST", "SECOND"]))
        for manual, own, other in (("mat", "MAT RULES", "REFORMER RULES"), ("reformer", "REFORMER RULES", "MAT RULES")):
            prompt = answer_prompt(manual)
            self.assertIn(own, prompt)
            self.assertNotIn(other, prompt)
            self.assertIn('{"answer": "", "used": []}', prompt)

    def test_answer_prompt_speaks_to_the_instructor(self):
        for manual in ("mat", "reformer"):
            prompt = " ".join(answer_prompt(manual).split())
            self.assertIn("The person asking is the instructor", prompt)
            self.assertIn("Never give a cue without its original English, and never give only the English", prompt)
            self.assertIn("Never give medical information", prompt)
            self.assertIn("Call each exercise by its title in <context>", prompt)
            self.assertNotIn("get instructor help", prompt)
            self.assertIn("only in the language named in reply_language", prompt)
            self.assertIn("풋바 for footbar", prompt)
            self.assertIn("never write 발바", prompt)

    def test_answer_length_is_limited(self):
        self.ask("x", {"query": "x", "intent": "detail"}, {"answer": "ok.", "used": []})
        sent = json.loads(self.open.call_args.args[0].data)
        self.assertEqual(sent["max_output_tokens"], 400)
        for manual in ("mat", "reformer"):
            self.assertIn("full: at most 4 short sentences", answer_prompt(manual))

    def test_rewrite_prompt_handles_fillers_and_medical(self):
        prompt = " ".join(rewrite_prompt("mat", []).split())
        self.assertIn("Ignore fillers and hesitation", prompt)
        self.assertIn('"compare": false', prompt)
        self.assertIn("nor is a muscle that pulls, stretches or works too much", prompt)
        self.assertIn("changing a spring setting to another brand", prompt)
        self.assertIn("medical = ", prompt)
        self.assertIn("Translate a description closely", prompt)
        self.assertIn("소도구 is small apparatus", prompt)
        self.assertIn("is enough to search even when no exercise is named", prompt)
        self.assertIn("Holding or pulling a body part the wrong way is a problem", prompt)
        self.assertIn("A new question about technique is not medical", prompt)
        self.assertIn("Breathing, principles, teaching and class planning are not off_topic", prompt)
