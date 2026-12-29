"""Label-gated numeric date-of-birth recognizer.

Scores are heuristic: a validated, label-gated date uses a fixed base score
(0.75 by default) rather than a calibrated probability.
"""

from __future__ import annotations

import datetime
import re
from collections.abc import Callable, Iterable

from .base import KhmerBaseRecognizer, normalize_text

DEFAULT_POSITIVE_CONTEXT = (
    "ថ្ងៃខែឆ្នាំកំណើត",
    "ថ្ងៃខែកំណើត",
    "ថ្ងៃកំណើត",
    "កំណើត",
    "DOB",
    "D.O.B.",
    "date of birth",
    "birth date",
    "birthdate",
    "born",
)

DEFAULT_CONFLICTING_CONTEXT = (
    "ថ្ងៃចេញ",
    "ថ្ងៃផុតកំណត់",
    "ផុតកំណត់",
    "issue date",
    "expiry",
    "expires",
)

# Day-first and year-first candidates with a single consistent separator.
_DATE_PATTERN = re.compile(
    r"(?P<day_first>"
    r"(?P<df_day>[0-9]{2})(?P<df_sep>[/.\- ])(?P<df_month>[0-9]{2})"
    r"(?P=df_sep)(?P<df_year>[0-9]{4})"
    r")"
    r"|"
    r"(?P<year_first>"
    r"(?P<yf_year>[0-9]{4})(?P<yf_sep>[/.\- ])(?P<yf_month>[0-9]{2})"
    r"(?P=yf_sep)(?P<yf_day>[0-9]{2})"
    r")"
)

MIN_BIRTH_YEAR = 1900


def _compile_label_pattern(label: str) -> re.Pattern[str]:
    escaped = re.escape(label)
    if label.isascii():
        return re.compile(rf"(?<![A-Za-z0-9_]){escaped}(?![A-Za-z0-9_])", re.IGNORECASE)
    return re.compile(escaped, re.IGNORECASE)


class KhmerDateOfBirthRecognizer(KhmerBaseRecognizer):
    """Detect numeric birth dates only when a DOB label is nearby.

    Supports day-first (``dd/mm/yyyy``, ``dd-mm-yyyy``, ``dd.mm.yyyy``, space
    separated) and year-first (``yyyy-mm-dd`` and variants) numeric dates.
    Dates must be real calendar dates, not in the future, and not before 1900.
    A nearer conflicting issue or expiry label rejects the match. Scores are
    heuristic.
    """

    ENTITY_TYPE = "DATE_OF_BIRTH"

    def __init__(
        self,
        *,
        supported_language: str = "km",
        name: str | None = None,
        version: str = "0.1.0",
        today: datetime.date | Callable[[], datetime.date] | None = None,
        base_score: float = 0.75,
        context_before: int = 40,
        context_after: int = 10,
        positive_context: Iterable[str] | None = None,
        conflicting_context: Iterable[str] | None = None,
    ) -> None:
        self._today = today
        self.base_score = base_score
        super().__init__(
            supported_language=supported_language,
            name=name or "KhmerDateOfBirthRecognizer",
            version=version,
            context_before=context_before,
            context_after=context_after,
            positive_context=positive_context or list(DEFAULT_POSITIVE_CONTEXT),
            conflicting_context=conflicting_context or list(DEFAULT_CONFLICTING_CONTEXT),
        )
        self._positive_patterns = [_compile_label_pattern(label) for label in self.positive_context]
        self._conflicting_patterns = [
            _compile_label_pattern(label) for label in self.conflicting_context
        ]

    def _resolve_today(self) -> datetime.date:
        value = self._today
        if callable(value):
            value = value()
        if isinstance(value, datetime.datetime):
            return value.date()
        if isinstance(value, datetime.date):
            return value
        return datetime.date.today()

    @staticmethod
    def _nearest_distance(
        normalized_text: str,
        start: int,
        end: int,
        patterns: list[re.Pattern[str]],
        context_before: int,
        context_after: int,
    ) -> int | None:
        best: int | None = None
        left_start = max(0, start - context_before)
        # Keep context on the date's own line: stop at the last line break
        # before the date (handles \n, \r, and \r\n).
        left_newline = max(
            normalized_text.rfind("\n", left_start, start),
            normalized_text.rfind("\r", left_start, start),
        )
        if left_newline != -1:
            left_start = left_newline + 1
        left = normalized_text[left_start:start]
        if left:
            for pattern in patterns:
                for match in pattern.finditer(left):
                    distance = start - (left_start + match.end())
                    if best is None or distance < best:
                        best = distance
        right_end = min(len(normalized_text), end + context_after)
        # Likewise stop the right window at the next line break.
        next_breaks = [
            index
            for index in (
                normalized_text.find("\n", end, right_end),
                normalized_text.find("\r", end, right_end),
            )
            if index != -1
        ]
        if next_breaks:
            right_end = min(next_breaks)
        right = normalized_text[end:right_end]
        if right:
            for pattern in patterns:
                for match in pattern.finditer(right):
                    distance = match.start()
                    if best is None or distance < best:
                        best = distance
        return best

    @staticmethod
    def _parse_date(match: re.Match[str], today: datetime.date) -> datetime.date | None:
        if match.group("df_day") is not None:
            day = int(match.group("df_day"))
            month = int(match.group("df_month"))
            year = int(match.group("df_year"))
        else:
            year = int(match.group("yf_year"))
            month = int(match.group("yf_month"))
            day = int(match.group("yf_day"))
        if year < MIN_BIRTH_YEAR:
            return None
        try:
            parsed = datetime.date(year, month, day)
        except ValueError:
            return None
        if parsed > today:
            return None
        return parsed

    @staticmethod
    def _adjacent_ascii_alnum(normalized_text: str, start: int, end: int) -> bool:
        if start > 0:
            previous = normalized_text[start - 1]
            if previous.isascii() and previous.isalnum():
                return True
        if end < len(normalized_text):
            following = normalized_text[end]
            if following.isascii() and following.isalnum():
                return True
        return False

    def analyze(self, text: str, entities: list[str] | None, nlp_artifacts=None) -> list:
        if not text:
            return []
        if entities and self.ENTITY_TYPE not in entities:
            return []
        today = self._resolve_today()
        normalized = normalize_text(text)
        results = []
        seen: set[tuple[int, int]] = set()
        for match in _DATE_PATTERN.finditer(normalized):
            start, end = match.span()
            if self._adjacent_ascii_alnum(normalized, start, end):
                continue
            parsed = self._parse_date(match, today)
            if parsed is None:
                continue
            positive_distance = self._nearest_distance(
                normalized,
                start,
                end,
                self._positive_patterns,
                self.context_before,
                self.context_after,
            )
            if positive_distance is None:
                continue
            conflict_distance = self._nearest_distance(
                normalized,
                start,
                end,
                self._conflicting_patterns,
                self.context_before,
                self.context_after,
            )
            if conflict_distance is not None and conflict_distance <= positive_distance:
                continue
            if (start, end) in seen:
                continue
            seen.add((start, end))
            results.append(
                self._make_result(
                    text,
                    self.ENTITY_TYPE,
                    start,
                    end,
                    self.base_score,
                    normalized_value=parsed.isoformat(),
                    context_hit_flag=True,
                    conflict_hit=False,
                )
            )
        results.sort(key=lambda item: (item.start, -item.score, item.end))
        return results
