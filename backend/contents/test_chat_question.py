from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from .chat_question import Motion, understand
from .chat_retrieval import plan_answer
from .member_chat import complete_question
from .textbook_bulk import TOPICS


def motion(motion_id, name, chapter="FIRST PART", *aliases):
    return Motion(motion_id, name, motion_id.split("-")[0], chapter, "Synthetic notes", aliases)


MOTIONS = [
    motion("reformer-001", "Footwork – Sample Heels", "HIP & LEG WORK"),
    motion("reformer-002", "Footwork – Sample Toes", "HIP & LEG WORK"),
    motion("reformer-003", "Hundreds", "AB WORK"),
    motion("reformer-004", "Mermaid"),
    motion("mat-001", "The Hundred"),
    motion("mat-002", "Swan Prep", "FIRST PART", "swan"),
    motion("mat-003", "The Swan Dive"),
    motion("mat-004", "The Sample Saw", "FIRST PART", "saw"),
]


class UnderstandTests(SimpleTestCase):
    def check(self, question, kind, ids=(), *context):
        plan = understand(question, MOTIONS, *context)
        self.assertEqual((plan.kind, [found.motion_id for found in plan.motions]), (kind, list(ids)), question)
        return plan

    def test_answers_named_motions(self):
        self.check("Swan Dive 시작 자세", "answer", ["mat-003"])
        self.check("What is a common mistake in the Saw?", "answer", ["mat-004"])
        self.check("Hundreds setup on the reformer", "answer", ["reformer-003"])
        self.check("Mermaid and saw breathing", "answer", ["reformer-004", "mat-004"])

    def test_reads_korean_names(self):
        self.check("스완다이브 호흡", "answer", ["mat-003"])
        self.check("리포머 헌드레드는 어떻게 해?", "answer", ["reformer-003"])
        self.check("백신 주의할 점", "ask_motion")

    def test_asks_which_motion(self):
        self.check("Common mistake 알려줘", "ask_motion")
        for question in ("Footwork 실수는?", "풋워크 실수는?"):
            self.check(question, "choose_motion", ["reformer-001", "reformer-002"])
        self.check("헌드레드 호흡", "choose_motion", ["reformer-003", "mat-001"])
        self.check("하체 운동 주의할 점", "choose_motion", ["reformer-001", "reformer-002"])

    def test_asks_which_topic(self):
        self.check("Mermaid 알려줘", "choose_topic", ["reformer-004"])
        self.check("What is the Mermaid?", "choose_topic", ["reformer-004"])
        self.assertTrue(self.check("Does Mermaid use the foot loops?", "answer", ["reformer-004"]).whole)

    def test_suggests_similar_spelling(self):
        self.check("What is a common mistake in the Footworkj?", "did_you_mean", ["reformer-001", "reformer-002"])
        self.check("Mermiad caution", "did_you_mean", ["reformer-004"])
        self.check("헌드래드 호흡", "did_you_mean", ["reformer-003", "mat-001"])

    def test_lists_motions(self):
        plan = self.check("reformer운동중에 하체 운동들 1개만 줘", "list", ["reformer-001"])
        self.assertEqual(plan.total, 2)
        self.check("매트 동작 목록", "list", ["mat-001", "mat-002", "mat-003", "mat-004"])
        self.check("매트 하체 운동 추천", "none")

    def test_uses_conversation_only_when_needed(self):
        self.check("그럼 호흡은?", "answer", ["reformer-004"], "reformer-004")
        self.check("Footwork 실수는?", "answer", ["reformer-002"], "reformer-002")
        self.check("Footworkj 실수는?", "answer", ["reformer-002"], "reformer-002")
        self.check("Saw 실수는?", "answer", ["mat-004"], "reformer-004")
        self.check("오늘 날씨 어때?", "none", [], "reformer-004")
        plan = self.check("Mermaid", "answer", ["reformer-004"], "", "Common mistake 알려줘")
        self.assertEqual(plan.topics, {"common mistake"})

    def test_leaves_other_questions_to_instructor(self):
        for question in ("허리가 아픈데 Mermaid 해도 돼?", "Is Mermaid safe during pregnancy?", "오늘 날씨 어때?",
                         "What is the weather today?", "로그인이 안 돼요"):
            self.check(question, "none")

    def test_model_question_names_the_motion(self):
        mermaid = [MOTIONS[3]]
        self.assertEqual(complete_question("Mermaid setup", "", mermaid), "Mermaid setup")
        self.assertEqual(complete_question("그럼 호흡은?", "", mermaid), "그럼 호흡은? (Mermaid)")
        self.assertEqual(complete_question("인어", "실수는?", mermaid), "실수는? 인어 (Mermaid)")

    def test_topic_markers_are_unique(self):
        # 검색은 소제목마다 첫 검색어로 문단을 구분한다.
        markers = [terms[0] for terms in TOPICS.values()]
        for marker in markers:
            self.assertEqual(sum(marker in terms for terms in TOPICS.values()), 1, marker)


@override_settings(NEO4J_URI="bolt://127.0.0.1:7687")
class PlanAnswerTests(SimpleTestCase):
    @patch("contents.chat_retrieval.catalog_session")
    def test_reads_sections_only_to_answer(self, catalog):
        session = catalog.return_value.__enter__.return_value
        session.run.return_value = [{
            "motion_id": "reformer-004", "name": "Mermaid", "apparatus": "reformer", "chapter": "FIRST PART",
            "textbook": "Synthetic notes", "aliases": ["mermaid"],
        }]
        plan, evidence, sources, links = plan_answer("Mermaid")
        self.assertEqual((plan.kind, evidence, sources, links), ("choose_topic", [], [], []))
        session.run.assert_called_once()

        rows = session.run.return_value
        link = {"motionId": "reformer-004", "name": "Mermaid"}
        session.run.side_effect = [rows, [
            {"textbook": "Synthetic notes", "page": 2, "excerpt": "First.", "link": link},
            {"textbook": "Synthetic notes", "page": 2, "excerpt": "Second.", "link": link},
        ]]
        _, evidence, sources, links = plan_answer("Mermaid breathing")
        self.assertEqual((evidence, sources, links), (["First.", "Second."], ["Synthetic notes · p. 2"], [link]))
        values = session.run.call_args.kwargs
        self.assertEqual((values["ids"], values["terms"], values["whole"]), (["reformer-004"], ["movement"], False))
