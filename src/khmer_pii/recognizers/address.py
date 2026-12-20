from __future__ import annotations

import re

from .base import KhmerBaseRecognizer, load_admin_units, normalize_text

_DELIMITERS = ",.;:\n\r។៕៖!?"


class KhmerAddressRecognizer(KhmerBaseRecognizer):
    """Small parser for Khmer addresses built from street and admin-unit keywords."""

    ENTITY_TYPE = "ADDRESS"

    def __init__(
        self,
        *,
        multi_unit_score: float = 0.80,
        single_unit_score: float = 0.50,
        max_unit_chars: int = 60,
        max_units: int = 20,
        stop_words: tuple[str, ...] = ("បាន", "ដែល", "គឺ", "ហើយ", "នៅ"),
        label: str = "អាសយដ្ឋាន",
        supported_language: str = "km",
        name: str | None = None,
    ) -> None:
        self.multi_unit_score = multi_unit_score
        self.single_unit_score = single_unit_score
        self.max_unit_chars = max_unit_chars
        self.max_units = max_units
        self.stop_words = tuple(stop_words)
        self.label = label
        admin_units = load_admin_units()
        self.canonical_by_keyword = dict(admin_units)
        keywords = sorted(self.canonical_by_keyword, key=len, reverse=True)
        self._keyword_re = re.compile("|".join(re.escape(kw) for kw in keywords))
        self._delimiter_re = re.compile(f"[{re.escape(_DELIMITERS)}]")
        if self.stop_words:
            words = "|".join(re.escape(word) for word in self.stop_words)
            self._stop_re = re.compile(rf"(?<!\S)(?:{words})")
        else:
            self._stop_re = None
        super().__init__(
            supported_language=supported_language, name=name or "KhmerAddressRecognizer"
        )

    def _unit_end(self, text: str, name_start: int) -> int:
        limit = min(len(text), name_start + self.max_unit_chars)
        stops = [limit]

        delimiter = self._delimiter_re.search(text, name_start, limit)
        if delimiter:
            stops.append(delimiter.start())

        if self._stop_re is not None:
            stop_word = self._stop_re.search(text, name_start, limit)
            if stop_word:
                stops.append(stop_word.start())

        next_keyword = self._keyword_re.search(text, name_start + 1, limit)
        if next_keyword:
            stops.append(next_keyword.start())

        end = min(stops)
        while end > name_start and text[end - 1].isspace():
            end -= 1
        return end

    def _scan_units(self, normalized_text: str) -> list[tuple[int, int, str]]:
        units: list[tuple[int, int, str]] = []
        cursor = 0
        text_len = len(normalized_text)
        while len(units) < self.max_units:
            match = self._keyword_re.search(normalized_text, cursor)
            if not match:
                break
            keyword_start, keyword_end = match.span()
            canonical = self.canonical_by_keyword[match.group(0)]
            name_start = keyword_end
            while name_start < text_len and normalized_text[name_start] in " \t":
                name_start += 1
            if (
                name_start >= text_len
                or normalized_text[name_start] in _DELIMITERS
                or normalized_text[name_start].isspace()
            ):
                cursor = keyword_end
                continue
            unit_end = self._unit_end(normalized_text, name_start)
            if unit_end > name_start:
                units.append((keyword_start, unit_end, canonical))
                cursor = unit_end
            else:
                cursor = keyword_end
        return units

    @staticmethod
    def _merge_units(normalized_text: str, units: list[tuple[int, int, str]]) -> list[dict]:
        merged: list[dict] = []
        for start, end, canonical in units:
            if merged:
                previous = merged[-1]
                gap = normalized_text[previous["end"] : start]
                if gap and all(char in " \t" for char in gap):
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
        units = self._scan_units(normalized)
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
