"""Keyword retrieval over synthetic Reformer sections for the local demo."""

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class SampleSection:
    title: str
    page: int
    keywords: re.Pattern[str]
    text: str


MOTION = re.compile(r"(?<![a-z0-9])(?:the\s+hundred|hundreds?)(?![a-z0-9])|헌드레드")
SECTIONS = (
    SampleSection(
        title="준비",
        page=1,
        keywords=re.compile(r"준비|시작\s*자세|\b(?:set\s*up|starting position)\b"),
        text="샘플 준비 기록에는 ‘준비 확인’ 항목이 있습니다.",
    ),
    SampleSection(
        title="흔한 실수",
        page=2,
        keywords=re.compile(r"실수|\b(?:common\s+)?(?:mistakes?|errors?)\b"),
        text="샘플 실수 기록에는 ‘안내 순서를 빠뜨림’이라고 적혀 있습니다.",
    ),
)

NO_EVIDENCE = (
    "I couldn’t find an answer in the approved materials. "
    "Please check with your instructor."
)


def retrieve_sample_answer(question: str) -> tuple[str, list[str]]:
    normalized_question = unicodedata.normalize("NFKC", question).casefold()
    if not MOTION.search(normalized_question):
        return NO_EVIDENCE, []

    matches = [
        section for section in SECTIONS
        if section.keywords.search(normalized_question)
    ]
    if not matches:
        return NO_EVIDENCE, []

    return (
        " ".join(section.text for section in matches),
        [f"샘플 자료 · Hundreds · {section.title} · p. {section.page}" for section in matches],
    )
