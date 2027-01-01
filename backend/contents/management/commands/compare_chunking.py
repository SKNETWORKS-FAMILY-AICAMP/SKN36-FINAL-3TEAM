"""같은 질문으로 청킹 전략 A/B/C를 비교한다."""

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from contents import manual_search
from contents.manual_chunks import STRATEGIES
from contents.member_chat import MEDICAL, rewrite_question
from contents.models import ManualDocument

CUTS = (1, 3, 5)


class Command(BaseCommand):
    help = "정답 동작이 상위 1, 3, 5개 안에 든 질문 수를 전략, 교재, 언어별로 셉니다."

    def add_arguments(self, parser):
        parser.add_argument(
            "questions", help='[{"id", "manual", "answers": [동작 ID], "ko", "en"}] 형식의 JSON 파일. 저장소에 올리지 않습니다.')
        parser.add_argument("--rewrite", action="store_true", help="실제 챗봇처럼 AI로 질문을 바꾼 뒤 검색합니다. (요금 발생)")

    def handle(self, *args, **options):
        try:
            questions = json.loads(Path(options["questions"]).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as error:
            raise CommandError(f"질문 파일을 읽지 못했습니다. ({type(error).__name__})") from None
        known = set(ManualDocument.objects.values_list("id", flat=True))
        unknown = {answer for item in questions for answer in item["answers"]} - known
        if unknown:
            raise CommandError(f"저장되지 않은 정답 ID가 있습니다: {', '.join(sorted(unknown)[:5])}")
        scores, totals, missed = {}, {}, {strategy: [] for strategy in STRATEGIES}
        blocked = []
        for item in questions:
            for language in ("ko", "en"):
                if not item.get(language):
                    continue
                query = item[language]
                if options["rewrite"]:
                    if MEDICAL.search(query):
                        blocked.append(f"{item['id']}-{language}(medical)")
                        continue
                    plan = rewrite_question({"manual": item["manual"], "question": query}, None, [])
                    query = plan["query"]
                    if reason := plan["intent"] if plan["intent"] in ("medical", "off_topic") \
                            else "clarify" if plan["clarification"] else "":
                        blocked.append(f"{item['id']}-{language}({reason})")
                group = (item["manual"], language)
                totals[group] = totals.get(group, 0) + 1
                for strategy in STRATEGIES:
                    found = manual_search.search(item["manual"], query, strategy, limit=max(CUTS))
                    rank = next((index for index, name in enumerate(found, 1) if name in item["answers"]), 99)
                    for cut in CUTS:
                        key = (strategy, *group, cut)
                        scores[key] = scores.get(key, 0) + (rank <= cut)
                    if rank > 3:
                        missed[strategy].append(f"{item['id']}-{language}")
        self.stdout.write("strategy  group         total  top1  top3  top5")
        for strategy in STRATEGIES:
            rows = [(f"{manual}-{language}", total, [scores[strategy, manual, language, cut] for cut in CUTS])
                    for (manual, language), total in totals.items()]
            rows.append(("ALL", sum(totals.values()), [sum(row[2][index] for row in rows) for index in range(3)]))
            for name, total, counts in rows:
                self.stdout.write(f"{strategy:<9} {name:<13} {total:>5}  " + "  ".join(f"{count:>4}" for count in counts))
        if options["rewrite"]:
            self.stdout.write(f"Not answered in chat: {', '.join(blocked) or 'none'}")
        for strategy, names in missed.items():
            self.stdout.write(f"{strategy} missed top3: {', '.join(names) or 'none'}")
