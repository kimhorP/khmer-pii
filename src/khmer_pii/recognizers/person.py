from __future__ import annotations

import re

from .base import KhmerBaseRecognizer, load_data_lines, normalize_text

_TOKEN_RE = re.compile(r"""[^\s.,;:!?។៕៖"'()\[\]{}<>]+""")
_LINE_BREAK_CHARS = "\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029"
_CONTEXT_BREAK_CHARS = _LINE_BREAK_CHARS + "។៕!?.,;"


class KhmerPersonRecognizer(KhmerBaseRecognizer):
    """Lexicon and honorific baseline for Khmer person names.

    This is intentionally a baseline, not a general name detector. It requires a
    lexicon family name followed by one or two lexicon given names.
    """

    ENTITY_TYPE = "PERSON"

    def __init__(
        self,
        *,
        honorific_score: float = 0.70,
        label_score: float = 0.60,
        bare_score: float = 0.40,
        labels: tuple[str, ...] = ("ឈ្មោះ", "name"),
        supported_language: str = "km",
        name: str | None = None,
    ) -> None:
        self.honorific_score = honorific_score
        self.label_score = label_score
        self.bare_score = bare_score
        self.labels = {label.casefold() for label in labels}
        self.honorifics = set(load_data_lines("honorifics.txt"))
        self.family_names = set(load_data_lines("family_names.txt"))
        self.given_names = set(load_data_lines("given_names.txt"))
        self.stoplist = set(load_data_lines("name_stoplist.txt"))
        super().__init__(
            supported_language=supported_language, name=name or "KhmerPersonRecognizer"
        )

    @staticmethod
    def _context_gap_ok(text: str, previous_end: int, start: int) -> bool:
        gap = text[previous_end:start]
        return not any(char in gap for char in _CONTEXT_BREAK_CHARS)

    @staticmethod
    def _same_line_gap(text: str, previous_end: int, start: int) -> bool:
        gap = text[previous_end:start]
        return bool(gap) and all(char.isspace() and char not in _LINE_BREAK_CHARS for char in gap)

    def _tokens(self, text: str) -> list[tuple[str, int, int]]:
        return [(match.group(0), match.start(), match.end()) for match in _TOKEN_RE.finditer(text)]

    def _starts_next_name(self, text: str, tokens: list[tuple[str, int, int]], index: int) -> bool:
        token, _, end = tokens[index]
        if token not in self.family_names or token in self.stoplist:
            return False
        if index + 1 >= len(tokens):
            return False
        next_token, next_start, _ = tokens[index + 1]
        if next_token not in self.given_names or next_token in self.stoplist:
            return False
        return self._same_line_gap(text, end, next_start)

    def analyze(self, text: str, entities: list[str], nlp_artifacts=None) -> list:
        if not text:
            return []
        if entities and self.ENTITY_TYPE not in entities:
            return []

        normalized = normalize_text(text)
        tokens = self._tokens(normalized)
        results = []
        index = 0
        last_result_last_index = -1
        while index < len(tokens):
            token, start, _ = tokens[index]
            if token not in self.family_names or token in self.stoplist:
                index += 1
                continue

            if index + 1 >= len(tokens):
                index += 1
                continue
            next_token = tokens[index + 1][0]
            if next_token not in self.given_names or next_token in self.stoplist:
                index += 1
                continue
            if not self._same_line_gap(normalized, tokens[index][2], tokens[index + 1][1]):
                index += 1
                continue

            last_index = index + 1
            if (
                index + 2 < len(tokens)
                and self._same_line_gap(normalized, tokens[index + 1][2], tokens[index + 2][1])
                and tokens[index + 2][0] in self.given_names
                and tokens[index + 2][0] not in self.stoplist
                and not self._starts_next_name(normalized, tokens, index + 2)
            ):
                last_index = index + 2
            end = tokens[last_index][2]

            context_type = None
            context_token = None
            if index > 0 and index - 1 != last_result_last_index:
                previous_text = tokens[index - 1][0]
                previous_end = tokens[index - 1][2]
                if self._context_gap_ok(normalized, previous_end, start):
                    if previous_text in self.honorifics:
                        context_type = "honorific"
                        context_token = previous_text
                    elif previous_text.casefold() in self.labels:
                        context_type = "label"
                        context_token = previous_text

            if context_type == "honorific":
                score = self.honorific_score
            elif context_type == "label":
                score = self.label_score
            else:
                score = self.bare_score

            results.append(
                self._make_result(
                    text,
                    self.ENTITY_TYPE,
                    start,
                    end,
                    score,
                    normalized_value=normalized[start:end],
                    context_hit_flag=context_type is not None,
                    extra={
                        "context_type": context_type,
                        "context_token": context_token,
                        "token_count": last_index - index + 1,
                    },
                )
            )
            last_result_last_index = last_index
            index = last_index + 1
        return results
