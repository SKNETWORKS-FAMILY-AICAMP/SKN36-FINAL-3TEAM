"""Search the ignored local corpus on the Django development server."""

import json
import re
import unicodedata
from pathlib import Path


CORPUS_PATH = (
    Path(__file__).resolve().parents[2]
    / "data" / "reformer" / "reformer_section_chunks.json"
)
NO_EVIDENCE = (
    "I couldn’t find an answer in the approved materials. "
    "Please check with your instructor."
)
TOPICS = {
    "Exercise Focus & Anatomy": (
        "운동 목적", "어떤 근육", "근육", "focus", "anatomy", "muscle", "muscles",
    ),
    "Equipment Setup": ("기구 설정", "기구 준비", "equipment", "setup", "set up"),
    "Starting Position": ("준비 자세", "시작 자세", "준비", "start", "starting position"),
    "Movement & Breathing": ("동작 순서", "호흡", "breathing", "breath", "movement"),
    "Finishing Cues": ("마무리", "finish", "finishing"),
    "Caution": ("주의", "caution", "precaution", "precautions"),
    "Common mistake": ("흔한 실수", "실수", "mistake", "mistakes", "common error", "common errors"),
    "Correction": ("교정", "고치는 법", "correction", "corrections", "how to correct"),
    "Variations": ("변형", "variation", "variations"),
    "Key Positions": ("핵심 자세", "key position", "key positions"),
    "Spring & setup check": ("스프링", "spring", "springs"),
    "Teaching cue": ("티칭 큐", "큐잉", "teaching cue", "teaching cues", "cue", "cues"),
    "Another way to say it": ("다른 표현", "alternative cue", "another way to say"),
    "What to watch": ("관찰", "what to watch"),
}
MOTION_ALIASES = {"hundreds": ("hundred", "the hundred", "헌드레드")}


class ReformerCorpusUnavailable(Exception):
    """Local search data is absent or could not be read."""


def normalize(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(re.findall(r"[^\W_]+", normalized))


def match_term(question: str, term: str) -> bool:
    if term.isascii():
        # Korean particles may follow an English motion name without a space.
        return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", question) is not None
    return term in question


def load_corpus() -> tuple[str, list[dict]]:
    try:
        data = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ReformerCorpusUnavailable from error

    if not isinstance(data, dict):
        raise ReformerCorpusUnavailable
    title, chunks = data.get("manual_title"), data.get("chunks")
    if not isinstance(title, str) or not title or not isinstance(chunks, list) or not chunks:
        raise ReformerCorpusUnavailable

    for chunk in chunks:
        if not isinstance(chunk, dict):
            raise ReformerCorpusUnavailable
        motion = chunk.get("motion_name")
        if motion is not None and not isinstance(motion, str):
            raise ReformerCorpusUnavailable
        if not isinstance(chunk.get("section"), str) or not isinstance(chunk.get("text"), str):
            raise ReformerCorpusUnavailable
        if not isinstance(chunk.get("pdf_page"), int):
            raise ReformerCorpusUnavailable
        if chunk.get("printed_page") is not None and not isinstance(chunk["printed_page"], int):
            raise ReformerCorpusUnavailable
    return title, chunks


def search_reformer(question: str) -> tuple[str, list[str]]:
    title, chunks = load_corpus()
    query = normalize(question)
    names = sorted({chunk["motion_name"] for chunk in chunks if chunk["motion_name"]})
    matches_by_name = {}
    for name in names:
        normalized_name = normalize(name)
        aliases = (normalized_name, *MOTION_ALIASES.get(normalized_name, ()))
        matched_lengths = [len(alias) for alias in aliases if alias and match_term(query, alias)]
        if matched_lengths:
            matches_by_name[name] = max(matched_lengths)

    if not matches_by_name:
        return NO_EVIDENCE, []
    best_length = max(matches_by_name.values())
    best_names = {name for name, length in matches_by_name.items() if length == best_length}
    if len(best_names) != 1:
        return NO_EVIDENCE, []

    sections = {
        section for section, terms in TOPICS.items()
        if any(match_term(query, term) for term in terms)
    }
    matched = [
        chunk for chunk in chunks
        if chunk["motion_name"] in best_names and chunk["section"] in sections
    ]
    if not matched:
        return NO_EVIDENCE, []

    sources = []
    for chunk in matched:
        printed_page = chunk.get("printed_page")
        page = f"p. {printed_page}" if printed_page is not None else f"PDF page {chunk['pdf_page']}"
        sources.append(f"{title} · {chunk['motion_name']} · {chunk['section']} · {page}")

    answer = "\n\n".join(f"{chunk['section']}\n{chunk['text']}" for chunk in matched)
    return answer, sources
