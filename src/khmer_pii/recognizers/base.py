"""Shared infrastructure for Khmer PII recognizers.

Everything in this module is offline and model-free. Offsets are preserved
through normalization: every replacement is one code point for one code point.
"""

from __future__ import annotations

import copy
import heapq
import re
from collections.abc import Iterable
from functools import lru_cache
from importlib import resources
from typing import NamedTuple

from ..analyzer import EntityRecognizer
from ..results import AnalysisExplanation, RecognizerResult

# Khmer digits U+17E0..U+17E9 map to ASCII digits.
_DIGIT_MAP = {chr(0x17E0 + offset): str(offset) for offset in range(10)}
_DIGIT_MAP["\u200b"] = " "  # zero-width space
_DIGIT_MAP["\u2060"] = " "  # word joiner
_TRANSLATION = str.maketrans(_DIGIT_MAP)

_PLAIN_GROUP_RE = re.compile(r"[0-9]+")
_PAREN_GROUP_RE = re.compile(r"\(\s*\+?[0-9]+\s*\)|\+?[0-9]+")
_TWO_DIGIT_RE = re.compile(r"[0-9]{2}")
_GROUP_PUNCTUATION = {".", "/", "-"}
_CACHE_TEXT_LIMIT = 50_000


class DigitGroup(NamedTuple):
    """One numeric group token in normalized text with its original offsets."""

    start: int
    end: int
    digits: str
    length: int
    paren: bool = False
    plus: bool = False


def normalize_text(text: str) -> str:
    """Return a same-length copy of ``text`` with Khmer digits and joiners normalized."""
    return text.translate(_TRANSLATION)


def has_two_digit_run(normalized_text: str) -> bool:
    return _TWO_DIGIT_RE.search(normalized_text) is not None


def raw_file_extension_after(normalized_text: str, end: int) -> bool:
    suffix = normalized_text[end:]
    return bool(re.match(r"^\.[A-Za-z]", suffix))


def _tokenize_uncached(normalized_text: str, use_parens: bool) -> tuple[DigitGroup, ...]:
    pattern = _PAREN_GROUP_RE if use_parens else _PLAIN_GROUP_RE
    groups: list[DigitGroup] = []
    text_len = len(normalized_text)
    for match in pattern.finditer(normalized_text):
        start, end = match.span()
        if start > 0:
            previous = normalized_text[start - 1]
            if previous.isascii() and previous.isalnum():
                continue
        token = match.group(0)
        first = token[0]
        if end < text_len:
            following = normalized_text[end]
            if first == "(":
                if following.isascii() and following.isalpha():
                    continue
            elif following.isascii() and following.isalnum():
                continue
        if first == "(":
            inner = token[1:-1].strip()
            if inner.startswith("+"):
                digits = inner[1:]
                groups.append(DigitGroup(start, end, digits, len(digits), True, True))
            else:
                groups.append(DigitGroup(start, end, inner, len(inner), True, False))
            continue
        if first == "+":
            digits = token[1:]
            groups.append(DigitGroup(start, end, digits, len(digits), False, True))
        else:
            groups.append(DigitGroup(start, end, token, len(token), False, False))
    return tuple(groups)


@lru_cache(maxsize=4)
def _tokenize_small_cached(normalized_text: str, use_parens: bool) -> tuple[DigitGroup, ...]:
    return _tokenize_uncached(normalized_text, use_parens)


def _tokenize_cached(normalized_text: str, use_parens: bool) -> tuple[DigitGroup, ...]:
    if len(normalized_text) <= _CACHE_TEXT_LIMIT:
        return _tokenize_small_cached(normalized_text, use_parens)
    return _tokenize_uncached(normalized_text, use_parens)


_tokenize_cached.cache_info = _tokenize_small_cached.cache_info
_tokenize_cached.cache_clear = _tokenize_small_cached.cache_clear
_tokenize_cached.cache_parameters = _tokenize_small_cached.cache_parameters


def tokenize_digit_groups(normalized_text: str, *, allow_parens: bool = False) -> list[DigitGroup]:
    """Find digit-group tokens bounded away from ASCII letters and digits."""
    use_parens = allow_parens and ("(" in normalized_text or "+" in normalized_text)
    return list(_tokenize_cached(normalized_text, use_parens))


def separator_kind(text: str, left: DigitGroup, right: DigitGroup) -> str | None:
    """Classify the separator between adjacent digit groups, or None if invalid."""
    separator = text[left.end : right.start]
    if separator == "":
        return "paren" if left.paren else None
    if separator == " " or (separator and not separator.strip(" \t\xa0")):
        return "space"
    if separator in _GROUP_PUNCTUATION:
        return separator
    return None


def is_whitespace_separator(text: str, left: DigitGroup, right: DigitGroup) -> bool:
    return separator_kind(text, left, right) == "space"


def group_digit_fields(normalized_text: str, groups: list[DigitGroup]) -> list[list[DigitGroup]]:
    """Split digit groups into fields connected by valid grouping separators."""
    fields: list[list[DigitGroup]] = []
    current: list[DigitGroup] = []
    for group in groups:
        if current and separator_kind(normalized_text, current[-1], group) is not None:
            current.append(group)
        else:
            if current:
                fields.append(current)
            current = [group]
    if current:
        fields.append(current)
    return fields


def _fields_uncached(normalized_text: str, use_parens: bool) -> tuple[tuple[DigitGroup, ...], ...]:
    groups = _tokenize_uncached(normalized_text, use_parens)
    return tuple(tuple(field) for field in group_digit_fields(normalized_text, list(groups)))


@lru_cache(maxsize=4)
def _digit_group_fields_small_cached(
    normalized_text: str, use_parens: bool
) -> tuple[tuple[DigitGroup, ...], ...]:
    return _fields_uncached(normalized_text, use_parens)


def _digit_group_fields_cached(
    normalized_text: str, use_parens: bool
) -> tuple[tuple[DigitGroup, ...], ...]:
    if len(normalized_text) <= _CACHE_TEXT_LIMIT:
        return _digit_group_fields_small_cached(normalized_text, use_parens)
    return _fields_uncached(normalized_text, use_parens)


_digit_group_fields_cached.cache_info = _digit_group_fields_small_cached.cache_info
_digit_group_fields_cached.cache_clear = _digit_group_fields_small_cached.cache_clear
_digit_group_fields_cached.cache_parameters = _digit_group_fields_small_cached.cache_parameters


def digit_group_fields(
    normalized_text: str, *, allow_parens: bool = False
) -> tuple[tuple[DigitGroup, ...], ...]:
    use_parens = allow_parens and ("(" in normalized_text or "+" in normalized_text)
    return _digit_group_fields_cached(normalized_text, use_parens)


def raw_digit_after(normalized_text: str, end: int) -> bool:
    """Return True when an untokenized digit run starts after horizontal whitespace."""
    suffix = normalized_text[end:]
    stripped = suffix.lstrip(" \t\xa0")
    return bool(stripped) and stripped[0] in "0123456789"


def looks_like_date_groups(groups: list[DigitGroup]) -> bool:
    """Return True for common three-part date layouts such as 31/01/2026."""
    if len(groups) != 3:
        return False
    first, second, third = (group.digits for group in groups)
    if len(third) == 4 and third[:2] in ("19", "20"):
        return len(first) <= 3 and len(second) <= 2
    if len(first) == 4 and first[:2] in ("19", "20"):
        return len(second) <= 2 and len(third) <= 2
    return False


def contains_date_like_groups(groups: list[DigitGroup]) -> bool:
    """Return True if any consecutive three groups form a date layout."""
    return any(
        looks_like_date_groups(groups[index : index + 3]) for index in range(len(groups) - 2)
    )


def is_year_digits(digits: str) -> bool:
    return len(digits) == 4 and digits[:2] in ("19", "20")


def load_data_lines(filename: str) -> list[str]:
    """Read a packaged data file, one entry per non-comment line."""
    try:
        data = resources.files("khmer_pii.data").joinpath(filename).read_text(encoding="utf-8")
    except (FileNotFoundError, ModuleNotFoundError) as exc:  # pragma: no cover - packaging failure
        raise RuntimeError(f"Missing package data file: khmer_pii/data/{filename}") from exc
    lines = []
    for raw in data.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        lines.append(line)
    return lines


def load_admin_units() -> list[tuple[str, str]]:
    """Return ``(keyword, canonical_name)`` pairs sorted by keyword length descending."""
    pairs = []
    for line in load_data_lines("admin_units.txt"):
        parts = line.split("\t")
        keyword = parts[0].strip()
        canonical = parts[1].strip() if len(parts) > 1 and parts[1].strip() else keyword
        if keyword:
            pairs.append((keyword, canonical))
    pairs.sort(key=lambda item: len(item[0]), reverse=True)
    return pairs


def clamp_score(score: float) -> float:
    return round(max(0.0, min(1.0, score)), 4)


def context_window(normalized_text: str, start: int, end: int, before: int, after: int) -> str:
    left = normalized_text[max(0, start - before) : start]
    right = normalized_text[end : end + after]
    return f"{left} {right}".lower()


def context_hit(window: str, terms: Iterable[str]) -> bool:
    for term in terms:
        if term and term.lower() in window:
            return True
    return False


class KhmerBaseRecognizer(EntityRecognizer):
    """Base class with normalization, context scoring, and result metadata helpers."""

    ENTITY_TYPE = ""

    def __init__(
        self,
        *,
        supported_language: str = "km",
        name: str | None = None,
        version: str = "0.1.0",
        context_before: int = 20,
        context_after: int = 10,
        positive_context: Iterable[str] | None = None,
        conflicting_context: Iterable[str] | None = None,
    ) -> None:
        self.context_before = context_before
        self.context_after = context_after
        self.positive_context = [term.lower() for term in (positive_context or [])]
        self.conflicting_context = [term.lower() for term in (conflicting_context or [])]
        super().__init__(
            supported_entities=[self.ENTITY_TYPE],
            supported_language=supported_language,
            name=name or type(self).__name__,
            version=version,
            context=list(positive_context or []),
        )

    def load(self) -> None:
        # Recognizers are ready at construction; nothing to load.
        return None

    def _window(self, normalized_text: str, start: int, end: int) -> str:
        return context_window(normalized_text, start, end, self.context_before, self.context_after)

    def _context_flags(self, normalized_text: str, start: int, end: int) -> tuple[bool, bool]:
        window = self._window(normalized_text, start, end)
        return (
            context_hit(window, self.positive_context),
            context_hit(window, self.conflicting_context),
        )

    def _make_result(
        self,
        original_text: str,
        entity_type: str,
        start: int,
        end: int,
        score: float,
        *,
        normalized_value: str,
        context_hit_flag: bool,
        conflict_hit: bool = False,
        extra: dict | None = None,
    ) -> RecognizerResult:
        final_score = clamp_score(score)
        metadata = {
            "recognizer_name": self.name,
            "matched_text": original_text[start:end],
            "normalized_value": normalized_value,
            "context_hit": context_hit_flag,
            "conflict_hit": conflict_hit,
            "language": self.supported_language,
            # Context is scored inside the recognizer; keep the compatibility
            # metadata flag so consumers do not boost the same match twice.
            RecognizerResult.IS_SCORE_ENHANCED_BY_CONTEXT_KEY: True,
        }
        if extra:
            metadata.update(extra)
        return RecognizerResult(
            entity_type=entity_type,
            start=start,
            end=end,
            score=final_score,
            analysis_explanation=AnalysisExplanation(
                recognizer=self.name,
                original_score=final_score,
                textual_explanation=f"Detected by {self.name}",
            ),
            recognition_metadata=metadata,
        )


class KhmerRegexRecognizer(KhmerBaseRecognizer):
    """Regex recognizer with named group ``v``, digit-safe spans, and context scoring."""

    DEFAULT_PATTERNS: tuple[str, ...] = ()

    def __init__(
        self,
        *,
        patterns: Iterable[str | re.Pattern[str]] | None = None,
        base_score: float = 0.5,
        context_boost: float = 0.1,
        conflict_penalty: float = 0.2,
        supported_language: str = "km",
        name: str | None = None,
        context_before: int = 20,
        context_after: int = 10,
        positive_context: Iterable[str] | None = None,
        conflicting_context: Iterable[str] | None = None,
    ) -> None:
        self.base_score = base_score
        self.context_boost = context_boost
        self.conflict_penalty = conflict_penalty
        raw_patterns = list(patterns) if patterns is not None else list(self.DEFAULT_PATTERNS)
        self.patterns = [
            re.compile(pattern) if isinstance(pattern, str) else pattern for pattern in raw_patterns
        ]
        super().__init__(
            supported_language=supported_language,
            name=name,
            context_before=context_before,
            context_after=context_after,
            positive_context=positive_context,
            conflicting_context=conflicting_context,
        )

    def _default_score(self, context_hit_flag: bool, conflict_hit: bool) -> float:
        score = self.base_score
        if context_hit_flag:
            score += self.context_boost
        if conflict_hit:
            score -= self.conflict_penalty
        return score

    def _evaluate_match(
        self,
        normalized_text: str,
        start: int,
        end: int,
        context_hit_flag: bool,
        conflict_hit: bool,
    ) -> tuple[float, str, dict] | None:
        """Return ``(score, normalized_value, extra_metadata)`` or ``None`` to reject."""
        return (
            self._default_score(context_hit_flag, conflict_hit),
            normalized_text[start:end],
            {},
        )

    def analyze(self, text: str, entities: list[str], nlp_artifacts=None) -> list[RecognizerResult]:
        if not text:
            return []
        if entities and self.ENTITY_TYPE not in entities:
            return []

        normalized = normalize_text(text)
        results: list[RecognizerResult] = []
        seen: dict[tuple[int, int], RecognizerResult] = {}

        for pattern in self.patterns:
            for match in pattern.finditer(normalized):
                value = match.groupdict().get("v")
                if value is None:
                    value = match.group(0)
                if not value:
                    continue
                start = match.start("v") if "v" in match.groupdict() else match.start()
                end = match.end("v") if "v" in match.groupdict() else match.end()
                if start < 0 or end > len(text) or start >= end:
                    continue

                positive, conflict = self._context_flags(normalized, start, end)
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

        results.extend(seen.values())
        results.sort(key=lambda item: (item.start, -item.score, item.end))
        return results


def _dedupe_exact(results: list[RecognizerResult]) -> list[RecognizerResult]:
    """Keep one result per exact span and record losing types as competing."""
    by_span: dict[tuple[int, int], list[RecognizerResult]] = {}
    for result in results:
        by_span.setdefault((result.start, result.end), []).append(result)

    deduped: list[RecognizerResult] = []
    for (start, end), group in sorted(by_span.items()):
        if len(group) == 1:
            deduped.append(group[0])
            continue
        ordered = sorted(group, key=lambda item: (-float(item.score), item.entity_type))
        winner = ordered[0]
        losing_types = sorted(
            {item.entity_type for item in ordered[1:] if item.entity_type != winner.entity_type}
        )
        if losing_types:
            metadata = dict(winner.recognition_metadata or {})
            competing = list(metadata.get("competing_types", []))
            for losing_type in losing_types:
                if losing_type not in competing:
                    competing.append(losing_type)
            metadata["competing_types"] = competing
            winner.recognition_metadata = metadata
        deduped.append(winner)
    return deduped


def _prefer_same_type(candidate: RecognizerResult, current: RecognizerResult) -> bool:
    candidate_score = float(candidate.score)
    current_score = float(current.score)
    if candidate_score != current_score:
        return candidate_score > current_score
    candidate_length = candidate.end - candidate.start
    current_length = current.end - current.start
    if candidate_length != current_length:
        return candidate_length > current_length
    return candidate.start < current.start


def _merge_same_type(results: list[RecognizerResult]) -> list[RecognizerResult]:
    """Merge overlapping same-type spans into union spans.

    The union keeps the highest-scoring contributor's metadata. Ties prefer the
    longer original span and then the earlier start. Competing types from every
    contributor are preserved, and span-specific metadata is cleared when it no
    longer describes the union span.
    """
    by_type: dict[str, list[RecognizerResult]] = {}
    for result in results:
        by_type.setdefault(result.entity_type, []).append(result)

    merged: list[RecognizerResult] = []
    for group in by_type.values():
        ordered = sorted(group, key=lambda item: (item.start, item.end, -float(item.score)))
        index = 0
        while index < len(ordered):
            first = ordered[index]
            union_start = first.start
            union_end = first.end
            best = first
            contributors = [first]
            index += 1
            while index < len(ordered) and ordered[index].start < union_end:
                current = ordered[index]
                contributors.append(current)
                union_end = max(union_end, current.end)
                if _prefer_same_type(current, best):
                    best = current
                index += 1

            competing = set()
            for contributor in contributors:
                metadata = contributor.recognition_metadata or {}
                for entity_type in metadata.get("competing_types", []) or []:
                    if entity_type != best.entity_type:
                        competing.add(entity_type)

            span_changed = best.start != union_start or best.end != union_end
            base_metadata = best.recognition_metadata or {}
            existing_competing = set(base_metadata.get("competing_types", []) or [])
            metadata_changed = competing != existing_competing
            if not span_changed and not metadata_changed:
                merged.append(best)
                continue

            item = copy.copy(best)
            item.start = union_start
            item.end = union_end
            metadata = dict(base_metadata)
            if competing:
                metadata["competing_types"] = sorted(competing)
            else:
                metadata.pop("competing_types", None)
            if span_changed:
                metadata.pop("matched_text", None)
                metadata.pop("normalized_value", None)
            item.recognition_metadata = metadata
            merged.append(item)
    return merged


def _append_overlap(result: RecognizerResult, other: RecognizerResult) -> None:
    note = {"type": other.entity_type, "start": other.start, "end": other.end}
    metadata = dict(result.recognition_metadata or {})
    notes = list(metadata.get("overlaps", []))
    if note not in notes:
        notes.append(note)
    metadata["overlaps"] = notes
    result.recognition_metadata = metadata


def _annotate_different_type_overlaps(results: list[RecognizerResult]) -> list[RecognizerResult]:
    """Add overlap notes between different-type intersecting spans in near-linear time."""
    ordered = sorted(
        results,
        key=lambda item: (item.start, item.end, -float(item.score), item.entity_type),
    )
    active: list[tuple[int, int, RecognizerResult]] = []
    counter = 0
    for current in ordered:
        while active and active[0][0] <= current.start:
            heapq.heappop(active)
        if active:
            overlapping = sorted(
                active,
                key=lambda entry: (
                    entry[2].start,
                    entry[2].end,
                    -float(entry[2].score),
                    entry[2].entity_type,
                ),
            )
            for _, _, other in overlapping:
                if other.entity_type == current.entity_type:
                    continue
                _append_overlap(other, current)
                _append_overlap(current, other)
        heapq.heappush(active, (current.end, counter, current))
        counter += 1
    return ordered


def resolve_overlaps(results: list[RecognizerResult]) -> list[RecognizerResult]:
    """Apply the pack's overlap rules and return results sorted by start offset.

    Rules:
    1. Exact duplicate spans keep the highest score and record competing types.
    2. Same-type overlapping spans merge into a union span, keeping the highest
       score and that contributor's metadata on ties.
    3. Different-type overlaps keep both spans and add ``overlaps`` notes.
    """
    if not results:
        return []
    deduped = _dedupe_exact(list(results))
    merged = _merge_same_type(deduped)
    deduped = _dedupe_exact(merged)
    annotated = _annotate_different_type_overlaps(deduped)
    annotated.sort(key=lambda item: (item.start, item.end, -float(item.score), item.entity_type))
    return annotated
