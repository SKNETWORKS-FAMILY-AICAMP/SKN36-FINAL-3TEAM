"""동작 레코드에서 답변용 전체 글과 검색용 청크 A/B/C를 만든다.

A: 동작 전체 1개
B: A + 안전·교정 카드 1개
C: 동작 / 티칭 2개
공통 안내는 어떤 전략에서도 나누지 않는다.
"""

from .manual_parser import FOCUS, MOVEMENT

STRATEGIES = ("A", "B", "C")
CHECKS = "Practical check"
CARD = ("Purpose", "Caution", "Common mistake", "Correction", "Spring & setup check", "What to watch", CHECKS)
MOVEMENT_PART = ("Version", *FOCUS, "Mat Setup", "Equipment Setup", "Starting Position", MOVEMENT, "Finishing Cues")


def header(document):
    course = document.manual.capitalize()
    lines = [f"[{' | '.join(part for part in (course, document.chapter.title(), document.title) if part)}]"]
    if document.called:
        lines.append(f"Also called: {document.called}")
    return lines


def render(document, include=lambda name: True):
    """머리글과 고른 항목을 교재 순서대로 적는다. 교재 문장은 고치지 않는다."""
    if document.kind == "guide":
        return "\n".join([*header(document), document.sections[0][1]])
    lines = header(document)
    for name, value in document.sections:
        if not include(name):
            continue
        if name == MOVEMENT:
            lines.append(f"{name}:")
            lines.extend(f"- {step['breath']}: {step['text']}" if step["breath"] else f"- {step['text']}"
                         for step in value)
        elif name == "Equipment Setup":
            lines.append(f"{name}: Spring {document.spring}; Footbar {document.footbar}; "
                         f"Headrest {document.headrest}. {value}")
        else:
            lines.append(f"{name}: {value}")
    if include(CHECKS):
        lines.extend(f"{CHECKS}: {text.removeprefix('Practical check: ')}" for text in document.practical_checks)
    return "\n".join(lines)


def build_chunks(document, strategy):
    """[(부분, 검색용 글)]"""
    full = ("full", render(document))
    if document.kind == "guide" or strategy == "A":
        return [full]
    if strategy == "B":
        return [full, ("card", render(document, lambda name: name in CARD))]
    return [
        ("movement", render(document, lambda name: name in MOVEMENT_PART)),
        ("teaching", render(document, lambda name: name not in MOVEMENT_PART)),
    ]
