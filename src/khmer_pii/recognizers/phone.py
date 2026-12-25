from __future__ import annotations

import re
from functools import lru_cache

import phonenumbers

from .base import (
    DigitGroup,
    KhmerRegexRecognizer,
    contains_date_like_groups,
    digit_group_fields,
    has_two_digit_run,
    is_whitespace_separator,
    is_year_digits,
    normalize_text,
    raw_digit_after,
    raw_file_extension_after,
    separator_kind,
)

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


@lru_cache(maxsize=4096)
def validate_phone(value: str) -> tuple[bool, str]:
    """Validate a Cambodian phone candidate and return ``(is_valid, e164_or_digits)``.

    ``phonenumbers`` errors are caught and reported as invalid, never raised.
    libphonenumber treats some Cambodian 023 landline numbers as invalid, so they
    still match at the lower invalid score instead of being dropped.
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
    DEFAULT_PATTERNS: tuple[str, ...] = ()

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
        self._use_custom_patterns = patterns is not None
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

    @staticmethod
    def _candidate_digits(groups: list[DigitGroup]) -> str | None:
        if not groups or len(groups) > 6:
            return None
        if contains_date_like_groups(groups):
            return None
        first = groups[0]
        if first.plus and not first.digits.startswith("855"):
            return None
        if not (first.digits.startswith("0") or first.digits.startswith("855")):
            return None
        if len(groups) > 1 and any(group.paren or group.plus for group in groups[1:]):
            return None
        digits = "".join(group.digits for group in groups)
        if digits.startswith("855"):
            if len(digits) not in (11, 12):
                return None
        elif len(digits) not in (9, 10):
            return None
        return digits

    def _trailing_token_allowed(
        self,
        normalized_text: str,
        groups: list[DigitGroup],
        index: int,
        candidate_start_index: int,
    ) -> bool:
        if index != len(groups) - 1:
            return False
        token = groups[index]
        previous = groups[index - 1]
        separator = separator_kind(normalized_text, previous, token)
        if separator is None or token.plus:
            return False
        if token.paren:
            return is_year_digits(token.digits) and separator == "space"
        if is_year_digits(token.digits):
            return True
        if token.length > 2:
            return False
        if separator != "space":
            return False
        suffix = normalized_text[token.end :]
        if suffix == "" or suffix.strip() == "":
            if token.length == 1:
                return True
            candidate_digits = "".join(
                group.digits for group in groups[candidate_start_index:index]
            )
            if validate_phone(candidate_digits)[0] and int(token.digits) <= 59:
                return True
            return self._context_flags(
                normalized_text,
                groups[candidate_start_index].start,
                groups[index - 1].end,
            )[0]
        return bool(re.match(r"^[ \t\xa0]+[^\d\s]", suffix))

    def _leading_start_allowed(
        self,
        normalized_text: str,
        groups: list[DigitGroup],
        position: int,
        first_end_index: int,
    ) -> bool:
        if position == 0:
            return True
        previous = groups[position - 1]
        if (
            is_year_digits(previous.digits)
            and separator_kind(normalized_text, previous, groups[position]) is not None
        ):
            return True
        if not is_whitespace_separator(normalized_text, previous, groups[position]):
            return False
        combined = groups[position - 1 : first_end_index]
        if self._candidate_digits(combined) is not None:
            return False
        if len(combined) <= 6 and all(group.length <= 4 for group in combined):
            first = combined[0]
            starts_phone = first.digits.startswith("0") or (
                first.plus and first.digits.startswith("855")
            )
            if starts_phone or first.digits.startswith("855"):
                return False
        return True

    def _field_spans(
        self, normalized_text: str, groups: list[DigitGroup]
    ) -> list[tuple[int, int, str]]:
        count = len(groups)
        if (
            not count
            or raw_digit_after(normalized_text, groups[-1].end)
            or raw_file_extension_after(normalized_text, groups[-1].end)
        ):
            return []
        if max(group.length for group in groups) * 6 < 9:
            return []

        best_keys: list[tuple[int, int, int] | None] = [None] * count
        choice_spans: list[tuple[int, int, str] | None] = [None] * count
        choice_next: list[int] = [-1] * count
        choice_first_end: list[int] = [0] * count
        for position in range(count - 1, -1, -1):
            best: tuple[tuple[int, int, int], tuple[int, int, str], int, int] | None = None
            for size in range(1, min(6, count - position) + 1):
                subset = groups[position : position + size]
                digits = self._candidate_digits(subset)
                if digits is None:
                    continue
                end_index = position + size
                span = (subset[0].start, subset[-1].end, digits)
                if end_index == count:
                    key = (1, len(digits), -size)
                    next_position = -1
                elif best_keys[end_index] is not None:
                    suffix_key = best_keys[end_index]
                    key = (1 + suffix_key[0], max(len(digits), suffix_key[1]), -size)
                    next_position = end_index
                elif self._trailing_token_allowed(normalized_text, groups, end_index, position):
                    key = (1, len(digits), -size)
                    next_position = -1
                else:
                    continue
                if best is None or key < best[0]:
                    best = (key, span, next_position, end_index)
            if best is not None:
                best_keys[position] = best[0]
                choice_spans[position] = best[1]
                choice_next[position] = best[2]
                choice_first_end[position] = best[3]

        for position in range(count):
            if best_keys[position] is None:
                continue
            if not self._leading_start_allowed(
                normalized_text, groups, position, choice_first_end[position]
            ):
                continue
            spans = []
            cursor = position
            while cursor != -1:
                span = choice_spans[cursor]
                if span is not None:
                    spans.append(span)
                cursor = choice_next[cursor]
            return spans
        return []

    def analyze(self, text: str, entities: list[str], nlp_artifacts=None) -> list:
        if not text:
            return []
        if entities and self.ENTITY_TYPE not in entities:
            return []
        if self._use_custom_patterns:
            return super().analyze(text, entities, nlp_artifacts)

        normalized = normalize_text(text)
        if not has_two_digit_run(normalized):
            return []
        fields = digit_group_fields(normalized, allow_parens=True)
        seen = {}
        for field in fields:
            spans = self._field_spans(normalized, field)
            if not spans:
                continue
            positive, conflict = self._context_flags(normalized, spans[0][0], spans[-1][1])
            for start, end, _ in spans:
                decision = self._evaluate_match(normalized, start, end, positive, conflict)
                if decision is None:
                    continue
                score, normalized_value, extra = decision
                result = self._make_result(
                    text,
                    self.ENTITY_TYPE,
                    start,
                    end,
                    score,
                    normalized_value=normalized_value,
                    context_hit_flag=positive,
                    conflict_hit=conflict,
                    extra=extra,
                )
                key = (start, end)
                existing = seen.get(key)
                if existing is None or result.score > existing.score:
                    seen[key] = result
        results = list(seen.values())
        results.sort(key=lambda item: (item.start, -item.score, item.end))
        return results

    def _evaluate_match(
        self,
        normalized_text: str,
        start: int,
        end: int,
        context_hit_flag: bool,
        conflict_hit: bool,
    ) -> tuple[float, str, dict] | None:
        raw = normalized_text[start:end]
        digits = re.sub(r"\D", "", raw)
        if not digits:
            return None
        if digits.startswith("855"):
            if len(digits) not in (11, 12):
                return None
        elif len(digits) not in (9, 10):
            return None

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
