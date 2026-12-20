from __future__ import annotations

from .base import KhmerRegexRecognizer

_BANK_ACCOUNT_PATTERN = r"(?<!\d)(?P<v>\d{8,16})(?!\d)"

DEFAULT_POSITIVE_CONTEXT = (
    "គណនី",
    "ធនាគារ",
    "គណនីធនាគារ",
    "account",
    "bank account",
    "aba",
    "acleda",
    "wing",
    "canadia",
    "prasac",
    "ftb",
    "sathapana",
    "vattanac",
    "ucb",
    "j trust",
    "bred bank",
    "maybank",
    "hong leong",
    "cimb",
    "shinhan",
    "cambodia post bank",
    "amk",
    "hattha",
    "lolc",
    "phillip bank",
    "bidc",
    "chip mong",
)

DEFAULT_CONFLICTING_CONTEXT = (
    "ថ្ងៃ",
    "ខែ",
    "ឆ្នាំ",
    "រៀល",
    "ដុល្លារ",
    "តម្លៃ",
    "$",
    "៛",
    "date",
    "amount",
    "total",
)


class KhmerBankAccountRecognizer(KhmerRegexRecognizer):
    ENTITY_TYPE = "KH_BANK_ACCOUNT"
    DEFAULT_PATTERNS = (_BANK_ACCOUNT_PATTERN,)

    def __init__(
        self,
        *,
        base_score: float = 0.50,
        context_boost: float = 0.25,
        conflict_penalty: float = 0.25,
        min_digits: int = 8,
        max_digits: int = 16,
        requires_context: bool = True,
        supported_language: str = "km",
        positive_context: list[str] | None = None,
        conflicting_context: list[str] | None = None,
        name: str | None = None,
    ) -> None:
        self.min_digits = min_digits
        self.max_digits = max_digits
        self.requires_context = requires_context
        super().__init__(
            patterns=list(self.DEFAULT_PATTERNS),
            base_score=base_score,
            context_boost=context_boost,
            conflict_penalty=conflict_penalty,
            supported_language=supported_language,
            name=name or "KhmerBankAccountRecognizer",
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
        if not (self.min_digits <= len(value) <= self.max_digits):
            return None
        if self.requires_context and not context_hit_flag:
            return None
        score = self._default_score(context_hit_flag, conflict_hit)
        if score <= 0:
            return None
        return score, value, {"length": len(value), "validated": False}
