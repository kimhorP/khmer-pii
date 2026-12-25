from __future__ import annotations

import re
from bisect import bisect_left, bisect_right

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
    "ទូរសព្ទ",
    "លេខទូរសព្ទ",
    "ទាក់ទង",
    "phone",
    "tel",
    "call",
    "mobile",
)


class KhmerBankAccountRecognizer(KhmerRegexRecognizer):
    ENTITY_TYPE = "KH_BANK_ACCOUNT"
    DEFAULT_PATTERNS: tuple[str, ...] = ()
    MAX_GROUPS = 8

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

    def _candidate_digits(self, normalized_text: str, groups: list[DigitGroup]) -> str | None:
        if not groups or len(groups) > self.MAX_GROUPS:
            return None
        if any(group.plus for group in groups):
            return None
        if contains_date_like_groups(groups):
            return None
        if len(groups) > 1:
            if any(group.paren for group in groups[1:]):
                return None
            if any(group.length > 4 for group in groups):
                return None
            kinds = {
                separator_kind(normalized_text, groups[index - 1], groups[index])
                for index in range(1, len(groups))
            }
            if None in kinds:
                return None
            kinds.discard("paren")
            if len(kinds) > 1:
                return None
        digits = "".join(group.digits for group in groups)
        if not (self.min_digits <= len(digits) <= self.max_digits):
            return None
        return digits

    @staticmethod
    def _trailing_token_allowed(normalized_text: str, groups: list[DigitGroup], index: int) -> bool:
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
        if token.length > 2 or separator != "space":
            return False
        suffix = normalized_text[token.end :]
        if suffix == "" or suffix.strip() == "":
            return True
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
        if not is_whitespace_separator(normalized_text, groups[position - 1], groups[position]):
            return False
        combined = groups[position - 1 : first_end_index]
        if self._candidate_digits(normalized_text, combined) is not None:
            return False
        first = combined[0]
        if is_year_digits(first.digits):
            return True
        if len(combined) <= self.MAX_GROUPS and all(group.length <= 4 for group in combined):
            kinds = {
                separator_kind(normalized_text, combined[index - 1], combined[index])
                for index in range(1, len(combined))
            }
            if len(kinds) == 1 and next(iter(kinds)) not in (None, "paren"):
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
        if max(group.length for group in groups) * self.MAX_GROUPS < self.min_digits:
            return []

        preferred_boundaries: list[int] = []
        if count >= 4:
            prefix = (groups[0].digits, groups[1].digits)
            for boundary in range(1, count - 1):
                if (groups[boundary].digits, groups[boundary + 1].digits) == prefix:
                    preferred_boundaries.append(boundary)

        def crossing_count(position: int, end_index: int) -> int:
            return bisect_left(preferred_boundaries, end_index) - bisect_right(
                preferred_boundaries, position
            )

        best_keys: list[tuple[int, int, int] | None] = [None] * count
        choice_spans: list[tuple[int, int, str] | None] = [None] * count
        choice_next: list[int] = [-1] * count
        choice_first_end: list[int] = [0] * count
        for position in range(count - 1, -1, -1):
            best: tuple[tuple[int, int, int], tuple[int, int, str], int, int] | None = None
            for size in range(1, min(self.MAX_GROUPS, count - position) + 1):
                subset = groups[position : position + size]
                digits = self._candidate_digits(normalized_text, subset)
                if digits is None:
                    continue
                end_index = position + size
                span = (subset[0].start, subset[-1].end, digits)
                crossings = crossing_count(position, end_index)
                digits_length = len(digits)
                if end_index == count:
                    option_key = (crossings, 1, -digits_length)
                    next_position = -1
                elif best_keys[end_index] is not None:
                    suffix_key = best_keys[end_index]
                    option_key = (
                        crossings + suffix_key[0],
                        1 + suffix_key[1],
                        suffix_key[2] - digits_length,
                    )
                    next_position = end_index
                elif size == 1 or self._trailing_token_allowed(normalized_text, groups, end_index):
                    option_key = (crossings, 1, -digits_length)
                    next_position = -1
                else:
                    continue
                if best is None or option_key < best[0]:
                    best = (option_key, span, next_position, end_index)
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
        value = re.sub(r"\D", "", normalized_text[start:end])
        if not (self.min_digits <= len(value) <= self.max_digits):
            return None
        if self.requires_context and not context_hit_flag:
            return None
        score = self._default_score(context_hit_flag, conflict_hit)
        if score <= 0:
            return None
        return score, value, {"length": len(value), "validated": False}
