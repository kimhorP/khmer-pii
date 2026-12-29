"""Native, offline email address recognizer."""

from __future__ import annotations

import re

from .base import KhmerRegexRecognizer

# RFC 2606 reserves these TLDs for examples and testing. They are ordinary
# alphabetic TLDs, so the structural validator accepts them without a public
# suffix list or network lookup.
MAX_EMAIL_LENGTH = 1_000_000

_DOMAIN_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_TLD = r"(?:[A-Za-z]{2,63}|[Xx][Nn]--[A-Za-z0-9-]{1,59})"
_ATEXT_CHARS = r"A-Za-z0-9_!#$%&'*+/=?^`{|}~\-"
_LOCAL_PART_CHARS = rf"{_ATEXT_CHARS}."
_EMAIL_PATTERN = (
    rf"(?<![{_LOCAL_PART_CHARS}@])"
    r"(?P<v>"
    rf"[{_LOCAL_PART_CHARS}]+"
    r"@"
    rf"(?:{_DOMAIN_LABEL}\.)+"
    rf"{_TLD}"
    r")"
    rf"(?![{_ATEXT_CHARS}@])"
    r"(?!\.[A-Za-z0-9])"
)

_LOCAL_PART_RE = re.compile(rf"^[{_LOCAL_PART_CHARS}]+$")
_DOMAIN_LABEL_RE = re.compile(rf"^{_DOMAIN_LABEL}$")
_TLD_RE = re.compile(rf"^{_TLD}$")


class KhmerEmailRecognizer(KhmerRegexRecognizer):
    """Regex email recognizer with structural validation and no tldextract."""

    ENTITY_TYPE = "EMAIL_ADDRESS"
    DEFAULT_PATTERNS = (_EMAIL_PATTERN,)

    def __init__(
        self,
        *,
        supported_language: str = "en",
        name: str | None = None,
        base_score: float = 0.85,
        context_boost: float = 0.0,
        conflict_penalty: float = 0.0,
        context_before: int = 20,
        context_after: int = 10,
        positive_context: list[str] | tuple[str, ...] | None = None,
        conflicting_context: list[str] | tuple[str, ...] | None = None,
    ) -> None:
        super().__init__(
            patterns=[_EMAIL_PATTERN],
            base_score=base_score,
            context_boost=context_boost,
            conflict_penalty=conflict_penalty,
            supported_language=supported_language,
            name=name or "KhmerEmailRecognizer",
            context_before=context_before,
            context_after=context_after,
            positive_context=positive_context or ("email", "e-mail", "អ៊ីមែល"),
            conflicting_context=conflicting_context,
        )

    def validate_result(self, pattern_text: str) -> bool:
        if not isinstance(pattern_text, str) or not pattern_text:
            return False
        if len(pattern_text) > MAX_EMAIL_LENGTH:
            return False
        if pattern_text.count("@") != 1:
            return False
        local_part, _, domain = pattern_text.rpartition("@")
        if not local_part or not domain:
            return False
        if local_part.startswith(".") or local_part.endswith(".") or ".." in local_part:
            return False
        if _LOCAL_PART_RE.match(local_part) is None:
            return False
        if "." not in domain:
            return False
        labels = domain.split(".")
        if len(labels) < 2:
            return False
        if any(_DOMAIN_LABEL_RE.match(label) is None for label in labels):
            return False
        return _TLD_RE.match(labels[-1]) is not None

    def _evaluate_match(
        self,
        normalized_text: str,
        start: int,
        end: int,
        context_hit_flag: bool,
        conflict_hit: bool,
    ) -> tuple[float, str, dict] | None:
        value = normalized_text[start:end]
        if not self.validate_result(value):
            return None
        return (
            self._default_score(context_hit_flag, conflict_hit),
            value,
            {"validated": True},
        )
