"""Shared infrastructure for Khmer PII recognizers.

Everything in this module is offline and model-free. Offsets are preserved
through normalization: every replacement is one code point for one code point.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from importlib import resources

from presidio_analyzer import AnalysisExplanation, EntityRecognizer, RecognizerResult

# Khmer digits U+17E0..U+17E9 map to ASCII digits.
_DIGIT_MAP = {chr(0x17E0 + offset): str(offset) for offset in range(10)}
_DIGIT_MAP["\u200b"] = " "  # zero-width space
_DIGIT_MAP["\u2060"] = " "  # word joiner
_TRANSLATION = str.maketrans(_DIGIT_MAP)


def normalize_text(text: str) -> str:
    """Return a same-length copy of ``text`` with Khmer digits and joiners normalized."""
    return text.translate(_TRANSLATION)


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
            name=name,
            supported_language=supported_language,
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
            # Context is scored inside the recognizer; stop Presidio's default
            # lemma-based enhancer from boosting the same match twice.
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


def resolve_overlaps(results: list[RecognizerResult]) -> list[RecognizerResult]:
    """Apply the pack's overlap rules and return results sorted by start offset.

    Rules:
    1. Exact duplicate spans keep the highest score and record competing types.
    2. Same-type partial overlaps keep the higher score (longer span on ties).
    3. Different-type partial overlaps keep both and add an ``overlaps`` note.
    """
    if not results:
        return []

    # Step 1: deduplicate exact spans.
    by_span: dict[tuple[int, int], list[RecognizerResult]] = {}
    for result in results:
        by_span.setdefault((result.start, result.end), []).append(result)

    deduped: list[RecognizerResult] = []
    for (start, end), group in sorted(by_span.items()):
        if len(group) == 1:
            deduped.append(group[0])
            continue
        ordered = sorted(group, key=lambda item: (-item.score, item.entity_type))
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

    # Step 2/3: resolve partial overlaps in start order.
    kept: list[RecognizerResult] = []
    for candidate in sorted(deduped, key=lambda item: (item.start, -item.score, item.end)):
        overlapping_same = [
            item
            for item in kept
            if item.entity_type == candidate.entity_type
            and item.start < candidate.end
            and candidate.start < item.end
        ]
        if overlapping_same:
            existing = max(overlapping_same, key=lambda item: (item.score, item.end - item.start))
            candidate_wins = candidate.score > existing.score or (
                candidate.score == existing.score
                and (candidate.end - candidate.start) > (existing.end - existing.start)
            )
            if not candidate_wins:
                continue
            kept = [item for item in kept if item is not existing]

        different_overlaps = [
            item
            for item in kept
            if item.entity_type != candidate.entity_type
            and item.start < candidate.end
            and candidate.start < item.end
        ]
        if different_overlaps:
            candidate_meta = dict(candidate.recognition_metadata or {})
            candidate_notes = list(candidate_meta.get("overlaps", []))
            for other in different_overlaps:
                other_meta = dict(other.recognition_metadata or {})
                other_notes = list(other_meta.get("overlaps", []))
                other_notes.append(
                    {
                        "type": candidate.entity_type,
                        "start": candidate.start,
                        "end": candidate.end,
                    }
                )
                other_meta["overlaps"] = other_notes
                other.recognition_metadata = other_meta
                candidate_notes.append(
                    {"type": other.entity_type, "start": other.start, "end": other.end}
                )
            candidate_meta["overlaps"] = candidate_notes
            candidate.recognition_metadata = candidate_meta
        kept.append(candidate)

    kept.sort(key=lambda item: (item.start, item.end, -item.score))
    return kept
