from __future__ import annotations

import re
from bisect import bisect_left
from dataclasses import dataclass

from .base import KhmerBaseRecognizer, load_admin_units, load_data_lines, normalize_text

_DELIMITERS = ",.;:\n\r។៕៖!?"
_DEFAULT_STOP_WORDS = (
    "បាន",
    "ដែល",
    "គឺ",
    "ហើយ",
    "នៅ",
    "មាន",
    "មិន",
    "ត្រូវ",
    "អាច",
    "នឹង",
    "ប៉ុន្តែ",
    "ឬ",
    "និង",
    "រស់",
    "ធ្វើការ",
    "ទៅ",
    "មក",
    "ទូរសព្ទ",
    "លេខទូរសព្ទ",
    "ទាក់ទង",
    "អ៊ីមែល",
    "អត្តសញ្ញាណ",
    "អត្តសញ្ញាណប័ណ្ណ",
    "លេខអត្តសញ្ញាណ",
    "លេខសម្គាល់",
    "លិខិតឆ្លងដែន",
    "គណនី",
    "គណនីធនាគារ",
    "ធនាគារ",
    "ឈ្មោះ",
    "អាសយដ្ឋាន",
    "phone",
    "tel",
    "telephone",
    "call",
    "mobile",
    "email",
    "passport",
    "national id",
    "id card",
    "account",
    "bank account",
    "name",
    "address",
)
_KEYWORD_NON_ADDRESS_SUFFIXES = {
    "ភូមិ": ("សាស្ត្រ", "វិទ្យា"),
}
_KEYWORD_NON_ADDRESS_PREFIXES = {
    "ខណ្ឌ": ("លក្ខ",),
}
_COMPOUND_KEYWORD_PREFIXES = ("អនុ", "ឧប", "ប្រ", "មហា")
_EXTRA_ADMIN_UNITS = (("ផ្ទះលេខ", "house_number"),)
_STRUCTURED_BOUNDARY_PATTERN = (
    r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
    r"|(?<![A-Za-z0-9])[A-Za-z]\d{7}(?![A-Za-z0-9])"
    r"|(?<!\d)\d{8,}(?!\d)"
    r"|(?<![A-Za-z0-9])(?:\+?855|0)[ \t\xa0./-]*\d"
    r"|(?<!\d)(?:19|20)\d{2}(?!\d)"
    r"|(?<!\d)\d+(?:[.,]\d+)*(?=\s*(?:ដុល្លារ|រៀល|USD|KHR|\$|៛))"
    r"|[$៛]\s*\d+(?:[.,]\d+)*"
)


@dataclass
class _AddressSearchIndex:
    keyword_matches: list[tuple[int, int, str]]
    next_keyword_starts: list[int]
    delimiter_starts: list[int]
    stop_starts: list[int]
    person_starts: list[int]
    structured_starts: list[int]


def _first_at_or_after(positions: list[int], start: int) -> int | None:
    index = bisect_left(positions, start)
    if index < len(positions):
        return positions[index]
    return None


def _alternation(words: list[str]) -> str:
    ordered = sorted(set(words), key=len, reverse=True)
    return "|".join(re.escape(word) for word in ordered)


class KhmerAddressRecognizer(KhmerBaseRecognizer):
    """Small parser for Khmer addresses built from street and admin-unit keywords.

    Khmer stop words only terminate a unit at real boundaries (whitespace or
    non-Khmer characters), so unsegmented prose without a boundary is
    conservatively kept inside the address span rather than risking a tail leak.
    ``max_unit_chars`` is retained for API compatibility and no longer truncates
    units; long units extend to a natural boundary.
    """

    ENTITY_TYPE = "ADDRESS"

    def __init__(
        self,
        *,
        multi_unit_score: float = 0.80,
        single_unit_score: float = 0.50,
        max_unit_chars: int = 60,
        max_units: int = 20,
        stop_words: tuple[str, ...] = _DEFAULT_STOP_WORDS,
        label: str = "អាសយដ្ឋាន",
        supported_language: str = "km",
        name: str | None = None,
    ) -> None:
        self.multi_unit_score = multi_unit_score
        self.single_unit_score = single_unit_score
        # Kept for backwards compatibility: long units now extend to a natural
        # boundary rather than being truncated mid-unit.
        self.max_unit_chars = max_unit_chars
        self.max_units = max_units
        self.stop_words = tuple(stop_words)
        self.label = label
        admin_units = load_admin_units()
        for keyword, canonical in _EXTRA_ADMIN_UNITS:
            if keyword not in dict(admin_units):
                admin_units.append((keyword, canonical))
        self.canonical_by_keyword = dict(admin_units)
        keywords = sorted(self.canonical_by_keyword, key=len, reverse=True)
        self._keyword_re = re.compile("|".join(re.escape(kw) for kw in keywords))
        self._delimiter_re = re.compile(f"[{re.escape(_DELIMITERS)}]")
        if self.stop_words:
            khmer_words = [
                word
                for word in self.stop_words
                if any("\u1780" <= char <= "\u17ff" for char in word)
            ]
            latin_words = [word for word in self.stop_words if word not in khmer_words]
            stop_parts = []
            if khmer_words:
                stop_parts.append(rf"(?<![\u1780-\u17ff0-9A-Za-z])(?:{_alternation(khmer_words)})")
            if latin_words:
                stop_parts.append(
                    rf"(?<![A-Za-z0-9])(?:{_alternation(latin_words)})(?![A-Za-z0-9])"
                )
            self._stop_re = re.compile("|".join(stop_parts))
        else:
            self._stop_re = None

        families = load_data_lines("family_names.txt")
        givens = load_data_lines("given_names.txt")
        honorifics = load_data_lines("honorifics.txt")
        person_parts = []
        if honorifics:
            person_parts.append(rf"(?:{_alternation(honorifics)})(?=\s)")
        if families and givens:
            person_parts.append(rf"(?:{_alternation(families)})[ \t]+(?:{_alternation(givens)})")
        self._person_boundary_re = (
            re.compile(rf"(?<!\S)(?:{'|'.join(person_parts)})") if person_parts else None
        )
        self._structured_boundary_re = re.compile(_STRUCTURED_BOUNDARY_PATTERN)
        super().__init__(
            supported_language=supported_language, name=name or "KhmerAddressRecognizer"
        )

    def _build_index(self, text: str) -> _AddressSearchIndex | None:
        keyword_matches = [
            (match.start(), match.end(), match.group(0))
            for match in self._keyword_re.finditer(text)
        ]
        if not keyword_matches:
            return None
        next_keyword_starts = [
            start
            for start, _, _ in keyword_matches
            if not (start > 0 and "\u1780" <= text[start - 1] <= "\u17ff")
        ]
        delimiter_starts = [match.start() for match in self._delimiter_re.finditer(text)]
        stop_starts = []
        if self._stop_re is not None:
            stop_starts = [match.start() for match in self._stop_re.finditer(text)]
        person_starts = (
            [match.start() for match in self._person_boundary_re.finditer(text)]
            if self._person_boundary_re is not None
            else []
        )
        structured_starts = [match.start() for match in self._structured_boundary_re.finditer(text)]
        return _AddressSearchIndex(
            keyword_matches=keyword_matches,
            next_keyword_starts=next_keyword_starts,
            delimiter_starts=delimiter_starts,
            stop_starts=stop_starts,
            person_starts=person_starts,
            structured_starts=structured_starts,
        )

    def _unit_end(self, text: str, name_start: int, index: _AddressSearchIndex) -> int:
        # Extend to a natural boundary instead of truncating mid-unit, so long
        # unit names do not leave an unredacted tail.
        stops = [len(text)]
        for positions, threshold in (
            (index.delimiter_starts, name_start),
            (index.stop_starts, name_start + 1),
            (index.next_keyword_starts, name_start + 1),
            (index.person_starts, name_start + 1),
            (index.structured_starts, name_start + 1),
        ):
            position = _first_at_or_after(positions, threshold)
            if position is not None:
                stops.append(position)
        end = min(stops)
        while end > name_start and text[end - 1].isspace():
            end -= 1
        return end

    def _scan_units(
        self, normalized_text: str, index: _AddressSearchIndex
    ) -> list[tuple[int, int, str]]:
        units: list[tuple[int, int, str]] = []
        cursor = 0
        text_len = len(normalized_text)
        match_index = 0
        keyword_matches = index.keyword_matches
        while True:
            while match_index < len(keyword_matches) and keyword_matches[match_index][0] < cursor:
                match_index += 1
            if match_index >= len(keyword_matches):
                break
            keyword_start, keyword_end, keyword = keyword_matches[match_index]
            match_index += 1
            if any(
                keyword_start >= len(prefix)
                and normalized_text[keyword_start - len(prefix) : keyword_start] == prefix
                for prefix in _COMPOUND_KEYWORD_PREFIXES
            ):
                cursor = max(cursor, keyword_end)
                continue
            skip_prefixes = _KEYWORD_NON_ADDRESS_PREFIXES.get(keyword)
            if skip_prefixes and any(
                keyword_start >= len(prefix)
                and normalized_text[keyword_start - len(prefix) : keyword_start] == prefix
                for prefix in skip_prefixes
            ):
                cursor = max(cursor, keyword_end)
                continue
            skip_suffixes = _KEYWORD_NON_ADDRESS_SUFFIXES.get(keyword)
            if skip_suffixes and any(
                normalized_text.startswith(suffix, keyword_end) for suffix in skip_suffixes
            ):
                cursor = max(cursor, keyword_end)
                continue
            canonical = self.canonical_by_keyword[keyword]
            name_start = keyword_end
            while name_start < text_len and normalized_text[name_start] in " \t":
                name_start += 1
            if (
                name_start >= text_len
                or normalized_text[name_start] in _DELIMITERS
                or normalized_text[name_start].isspace()
            ):
                cursor = max(cursor, keyword_end)
                continue
            unit_end = self._unit_end(normalized_text, name_start, index)
            if unit_end > name_start:
                units.append((keyword_start, unit_end, canonical))
                cursor = unit_end
            else:
                cursor = max(cursor, keyword_end)
        return units

    def _merge_units(self, normalized_text: str, units: list[tuple[int, int, str]]) -> list[dict]:
        merged: list[dict] = []
        unit_limit = max(1, self.max_units)
        for start, end, canonical in units:
            if merged:
                previous = merged[-1]
                gap = normalized_text[previous["end"] : start]
                if (
                    len(previous["units"]) < unit_limit
                    and gap
                    and all(char in " \t" for char in gap)
                ):
                    previous["end"] = end
                    previous["units"].append(canonical)
                    continue
            merged.append({"start": start, "end": end, "units": [canonical]})
        return merged

    def analyze(self, text: str, entities: list[str], nlp_artifacts=None) -> list:
        if not text:
            return []
        if entities and self.ENTITY_TYPE not in entities:
            return []

        normalized = normalize_text(text)
        index = self._build_index(normalized)
        if index is None:
            return []
        units = self._scan_units(normalized, index)
        if not units:
            return []
        merged = self._merge_units(normalized, units)

        results = []
        for entry in merged:
            start, end = entry["start"], entry["end"]
            unit_count = len(entry["units"])
            score = self.multi_unit_score if unit_count >= 2 else self.single_unit_score
            window = self._window(normalized, start, end)
            has_label = self.label.lower() in window
            results.append(
                self._make_result(
                    text,
                    self.ENTITY_TYPE,
                    start,
                    end,
                    score,
                    normalized_value=normalized[start:end],
                    context_hit_flag=has_label,
                    extra={"unit_count": unit_count, "units": entry["units"]},
                )
            )
        return results
