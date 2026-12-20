from __future__ import annotations

import re

import phonenumbers

from .base import KhmerRegexRecognizer

_PHONE_PATTERN = r"(?<![\dA-Za-z])(?P<v>(?:\+?855|0)(?:[\s.\-]?\d){8,9})(?![\dA-Za-z])"

DEFAULT_POSITIVE_CONTEXT = (
    "ទូរសព្ទ",
    "លេខទូរសព្ទ",
    "ទាក់ទង",
    "មូលថ្ម",
    "phone",
    "tel",
    "call",
    "mobile",
)

DEFAULT_CONFLICTING_CONTEXT = (
    "អត្តសញ្ញាណ",
    "គណនី",
    "ថ្ងៃ",
    "ខែ",
    "ឆ្នាំ",
    "រៀល",
    "ដុល្លារ",
    "currency",
    "national id",
    "id card",
    "id number",
    "passport",
)


def validate_phone(value: str) -> tuple[bool, str]:
    """Validate a Cambodian phone candidate and return ``(is_valid, e164_or_digits)``.

    ``phonenumbers`` errors are caught and reported as invalid, never raised.
    """
    digits = re.sub(r"\D", "", value)
    if not digits:
        return False, digits
    candidate = f"+{digits}" if digits.startswith("855") else digits
    try:
        parsed = phonenumbers.parse(candidate, "KH")
        if phonenumbers.is_valid_number(parsed):
            return True, phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    except phonenumbers.NumberParseException:
        return False, digits
    return False, digits


class KhmerPhoneRecognizer(KhmerRegexRecognizer):
    ENTITY_TYPE = "PHONE_NUMBER"
    DEFAULT_PATTERNS = (_PHONE_PATTERN,)

    def __init__(
        self,
        *,
        base_score: float = 0.75,
        context_boost: float = 0.10,
        conflict_penalty: float = 0.20,
        invalid_score: float = 0.45,
        supported_language: str = "km",
        patterns: list[str] | None = None,
        positive_context: list[str] | None = None,
        conflicting_context: list[str] | None = None,
        name: str | None = None,
    ) -> None:
        self.invalid_score = invalid_score
        super().__init__(
            patterns=patterns or list(self.DEFAULT_PATTERNS),
            base_score=base_score,
            context_boost=context_boost,
            conflict_penalty=conflict_penalty,
            supported_language=supported_language,
            name=name or "KhmerPhoneRecognizer",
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
        raw = normalized_text[start:end]
        valid, e164 = validate_phone(raw)
        if valid:
            score = self._default_score(context_hit_flag, conflict_hit)
        else:
            score = self.invalid_score
            if context_hit_flag:
                score += self.context_boost
            if conflict_hit:
                score -= self.conflict_penalty
        return score, e164, {"validated": valid}
