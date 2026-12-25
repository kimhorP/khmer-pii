from __future__ import annotations

from .base import KhmerRegexRecognizer

DEFAULT_POSITIVE_CONTEXT = (
    "លិខិតឆ្លងដែន",
    "passport",
)


def build_passport_pattern(letter_count: int = 1, digit_count: int = 7) -> str:
    return (
        rf"(?<![A-Za-z0-9])(?P<v>[A-Za-z]{{{letter_count}}}\d{{{digit_count}}})"
        r"(?![A-Za-z0-9])"
    )


class KhmerPassportRecognizer(KhmerRegexRecognizer):
    ENTITY_TYPE = "KH_PASSPORT"

    def __init__(
        self,
        *,
        base_score: float = 0.55,
        context_boost: float = 0.25,
        conflict_penalty: float = 0.20,
        letter_count: int = 1,
        digit_count: int = 7,
        pattern: str | None = None,
        supported_language: str = "km",
        positive_context: list[str] | None = None,
        conflicting_context: list[str] | None = None,
        name: str | None = None,
    ) -> None:
        self.letter_count = letter_count
        self.digit_count = digit_count
        self.pattern = pattern or build_passport_pattern(letter_count, digit_count)
        super().__init__(
            patterns=[self.pattern],
            base_score=base_score,
            context_boost=context_boost,
            conflict_penalty=conflict_penalty,
            supported_language=supported_language,
            name=name or "KhmerPassportRecognizer",
            positive_context=positive_context or list(DEFAULT_POSITIVE_CONTEXT),
            conflicting_context=conflicting_context or [],
        )

    def _evaluate_match(
        self,
        normalized_text: str,
        start: int,
        end: int,
        context_hit_flag: bool,
        conflict_hit: bool,
    ) -> tuple[float, str, dict] | None:
        value = normalized_text[start:end]
        score = self._default_score(context_hit_flag, conflict_hit)
        if score <= 0:
            return None
        return score, value, {"validated": False}
