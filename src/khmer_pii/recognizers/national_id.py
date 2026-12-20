from __future__ import annotations

from .base import KhmerRegexRecognizer
from .phone import validate_phone

_NATIONAL_ID_PATTERN = r"(?<!\d)(?P<v>\d{9,10})(?!\d)"

DEFAULT_POSITIVE_CONTEXT = (
    "អត្តសញ្ញាណ",
    "អត្តសញ្ញាណប័ណ្ណ",
    "លេខអត្តសញ្ញាណ",
    "លេខសម្គាល់",
    "national id",
    "id card",
)

DEFAULT_CONFLICTING_CONTEXT = (
    "ថ្ងៃ",
    "ខែ",
    "ឆ្នាំ",
    "គណនី",
    "រៀល",
    "ដុល្លារ",
)


class KhmerNationalIdRecognizer(KhmerRegexRecognizer):
    ENTITY_TYPE = "KH_NATIONAL_ID"
    DEFAULT_PATTERNS = (_NATIONAL_ID_PATTERN,)

    def __init__(
        self,
        *,
        base_score: float = 0.45,
        context_boost: float = 0.40,
        conflict_penalty: float = 0.30,
        accepted_lengths: tuple[int, ...] = (9, 10),
        ten_digit_base: float = 0.55,
        ten_digit_context_boost: float = 0.15,
        phone_conflict_penalty: float = 0.10,
        supported_language: str = "km",
        positive_context: list[str] | None = None,
        conflicting_context: list[str] | None = None,
        name: str | None = None,
    ) -> None:
        self.accepted_lengths = tuple(accepted_lengths)
        self.ten_digit_base = ten_digit_base
        self.ten_digit_context_boost = ten_digit_context_boost
        self.phone_conflict_penalty = phone_conflict_penalty
        super().__init__(
            patterns=list(self.DEFAULT_PATTERNS),
            base_score=base_score,
            context_boost=context_boost,
            conflict_penalty=conflict_penalty,
            supported_language=supported_language,
            name=name or "KhmerNationalIdRecognizer",
            positive_context=positive_context or list(DEFAULT_POSITIVE_CONTEXT),
            conflicting_context=conflicting_context or list(DEFAULT_CONFLICTING_CONTEXT),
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
        length = len(value)
        if length not in self.accepted_lengths:
            return None

        if length == 10:
            # Context is required for the 10-digit variant.
            if not context_hit_flag:
                return None
            score = self.ten_digit_base
            if context_hit_flag:
                score += self.ten_digit_context_boost
            if conflict_hit:
                score -= self.conflict_penalty
        else:
            score = self._default_score(context_hit_flag, conflict_hit)

        phone_valid, _ = validate_phone(value)
        if phone_valid:
            score -= self.phone_conflict_penalty

        if score <= 0:
            return None
        return (
            score,
            value,
            {
                "validated": length == 9,
                "length": length,
                "phone_conflict": phone_valid,
            },
        )
