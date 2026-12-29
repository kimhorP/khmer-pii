"""Bilingual analyzer: Khmer recognizers on original text, English NER on a Latin view."""

from __future__ import annotations

from .profiles import _validate_text_length, build_analyzer
from .recognizers import resolve_overlaps

_KHMER_BLOCKS = ((0x1780, 0x17FF), (0x19E0, 0x19FF))


def _is_khmer_char(char: str) -> bool:
    code = ord(char)
    return any(start <= code <= end for start, end in _KHMER_BLOCKS)


def build_latin_view(text: str) -> str:
    """Return a same-length view where Khmer-script characters become spaces."""
    return "".join(" " if _is_khmer_char(char) else char for char in text)


def contains_latin_letter(text: str, start: int, end: int) -> bool:
    return any(("a" <= char <= "z") or ("A" <= char <= "Z") for char in text[start:end])


class BilingualAnalyzer:
    """Compose a Khmer analyzer with an optional English analyzer."""

    def __init__(self, english_analyzer=None, khmer_analyzer=None) -> None:
        self.khmer_analyzer = khmer_analyzer or build_analyzer("khmer")
        self.english_analyzer = english_analyzer

    def analyze(self, text: str, entities: list[str] | None = None) -> list:
        if not isinstance(text, str):
            raise TypeError(f"text must be a string, got {type(text).__name__}")
        _validate_text_length(text)
        if not text.strip():
            return []

        khmer_results = list(
            self.khmer_analyzer.analyze(text=text, language="km", entities=entities)
        )
        if self.english_analyzer is None:
            return resolve_overlaps(khmer_results)

        latin_view = build_latin_view(text)
        english_results = self.english_analyzer.analyze(
            text=latin_view, language="en", entities=entities
        )
        filtered = []
        for result in english_results:
            if not contains_latin_letter(latin_view, result.start, result.end):
                continue
            metadata = dict(result.recognition_metadata or {})
            if "language" not in metadata:
                metadata["language"] = "en"
                result.recognition_metadata = metadata
            filtered.append(result)

        return resolve_overlaps(khmer_results + filtered)
