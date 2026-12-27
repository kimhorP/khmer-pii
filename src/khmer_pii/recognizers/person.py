from __future__ import annotations

import re

from .base import KhmerBaseRecognizer, load_data_lines, normalize_text

_TOKEN_RE = re.compile(r"""[^\s.,;:!?។៕៖"'()\[\]{}<>]+""")
_PAIRED_LATIN_NAME_RE = re.compile(
    r"[ \t]*\([ \t]*(?P<name>[A-Z][A-Za-z'\-]+(?:[ \t]+[A-Z][A-Za-z'\-]+){0,3})[ \t]*\)"
)
_REVERSE_PAIRED_LATIN_RE = re.compile(
    r"(?P<name>[A-Z][A-Za-z'\-]+(?:[ \t]+[A-Z][A-Za-z'\-]+){0,3})[ \t]*\([ \t]*\Z"
)
_LABELED_LATIN_NAME_RE = re.compile(
    r"(?P<label>(?:ឈ្មោះ[^\s:៖\n\r]*|"
    r"(?<![A-Za-z])(?i:full[ \t]+name|name|customer|contact[ \t]+person|"
    r"account[ \t]+holder(?:[ \t]+name)?|employee(?:[ \t]+name)?)(?![A-Za-z]))"
    r"[ \t]*[:៖][ \t]*)"
    r"(?P<name>[A-Z][A-Za-z'\-]+(?:[ \t]+[A-Z][A-Za-z'\-]+){0,3})"
    r"(?![A-Za-z])"
)
_KHMER_LATIN_INITIALS = {
    "ក": frozenset("k"),
    "ខ": frozenset("k"),
    "គ": frozenset("k"),
    "ឃ": frozenset("k"),
    "ង": frozenset("n"),
    "ច": frozenset("cj"),
    "ឆ": frozenset("c"),
    "ជ": frozenset("cj"),
    "ឈ": frozenset("c"),
    "ញ": frozenset("n"),
    "ដ": frozenset("dt"),
    "ឋ": frozenset("t"),
    "ឌ": frozenset("d"),
    "ឍ": frozenset("t"),
    "ណ": frozenset("n"),
    "ត": frozenset("t"),
    "ថ": frozenset("t"),
    "ទ": frozenset("t"),
    "ធ": frozenset("t"),
    "ន": frozenset("n"),
    "ប": frozenset("bp"),
    "ផ": frozenset("p"),
    "ព": frozenset("pb"),
    "ភ": frozenset("p"),
    "ម": frozenset("m"),
    "យ": frozenset("y"),
    "រ": frozenset("r"),
    "ល": frozenset("l"),
    "វ": frozenset("vw"),
    "ស": frozenset("s"),
    "ហ": frozenset("h"),
    "ឡ": frozenset("l"),
    "អ": frozenset("aeiou"),
}
for _vowel in "ឣឤឥឦឧឨឩឪឫឬឭឮឯឰឱឲឳ":
    _KHMER_LATIN_INITIALS[_vowel] = frozenset("aeiou")
_LINE_BREAK_CHARS = "\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029"
_CONTEXT_BREAK_CHARS = _LINE_BREAK_CHARS + "។៕!?.,;"
# Common words that can follow a family name in running prose; an unlisted
# given name is only accepted after a strong honorific or label cue.
_COMMON_NON_NAME_TOKENS = frozenset(
    {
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
        "ទៅ",
        "មក",
        "ធ្វើ",
        "និយាយ",
        "ថា",
        "ជា",
        "នៃ",
        "ក្នុង",
        "លើ",
        "ក្រោម",
        "ពី",
        "ដល់",
        "សម្រាប់",
        "អំពី",
        "ព្រោះ",
        "បើ",
        "ទោះ",
        "ដើម្បី",
        "ព្រម",
        "យល់",
        "ផ្តល់",
        "បង់",
        "ទទួល",
        "គោរព",
        "បំពេញ",
    }
)
_NON_NAME_PREFIXES = (
    "បាន",
    "មិន",
    "នៅ",
    "ដែល",
    "ត្រូវ",
    "អាច",
    "នឹង",
    "មាន",
    "ហើយ",
    "គឺ",
    "និង",
    "ឬ",
    "ទៅ",
    "មក",
    "ធ្វើ",
    "និយាយ",
    "ថា",
    "ជា",
    "នៃ",
    "ក្នុង",
    "លើ",
    "ក្រោម",
    "ពី",
    "ដល់",
    "សម្រាប់",
    "អំពី",
    "ព្រោះ",
    "បើ",
    "ទោះ",
    "ដើម្បី",
)


class KhmerPersonRecognizer(KhmerBaseRecognizer):
    """Lexicon and honorific baseline for Khmer person names.

    This is intentionally a baseline, not a general name detector. It requires a
    lexicon family name followed by one or two given names. In honorific or label
    context, an unknown given-name token is accepted at a lower score. A Latin
    transliteration in parentheses directly after a detected Khmer name is
    emitted as a separate PERSON span.
    """

    ENTITY_TYPE = "PERSON"

    def __init__(
        self,
        *,
        honorific_score: float = 0.70,
        label_score: float = 0.60,
        bare_score: float = 0.40,
        unknown_given_penalty: float = 0.10,
        paired_latin_score: float = 0.65,
        labeled_latin_score: float = 0.55,
        labels: tuple[str, ...] = ("ឈ្មោះ", "name"),
        supported_language: str = "km",
        name: str | None = None,
    ) -> None:
        self.honorific_score = honorific_score
        self.label_score = label_score
        self.bare_score = bare_score
        self.unknown_given_penalty = unknown_given_penalty
        self.paired_latin_score = paired_latin_score
        self.labeled_latin_score = labeled_latin_score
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

    @staticmethod
    def _looks_like_unknown_given_name(token: str) -> bool:
        if len(token) < 2:
            return False
        if not all("\u1780" <= char <= "\u17ff" for char in token):
            return False
        if any("\u17e0" <= char <= "\u17e9" for char in token):
            return False
        if token in _COMMON_NON_NAME_TOKENS:
            return False
        return not any(token.startswith(prefix) for prefix in _NON_NAME_PREFIXES)

    @staticmethod
    def _latin_matches_khmer(khmer_text: str, latin_text: str) -> bool:
        khmer_tokens = khmer_text.split()
        latin_tokens = latin_text.split()
        if not khmer_tokens or not latin_tokens or len(latin_tokens) > len(khmer_tokens):
            return False
        options = []
        for token in khmer_tokens:
            allowed = _KHMER_LATIN_INITIALS.get(token[0])
            if not allowed:
                return False
            options.append(allowed)
        latin_initials = [token[0].casefold() for token in latin_tokens]
        used = [False] * len(options)

        def assign(position: int) -> bool:
            if position == len(latin_initials):
                return True
            for option_index, allowed in enumerate(options):
                if not used[option_index] and latin_initials[position] in allowed:
                    used[option_index] = True
                    if assign(position + 1):
                        return True
                    used[option_index] = False
            return False

        return assign(0)

    @staticmethod
    def _paired_latin_span(normalized: str, end: int, khmer_text: str) -> tuple[int, int] | None:
        match = _PAIRED_LATIN_NAME_RE.match(normalized, end)
        if match is None:
            return None
        if not KhmerPersonRecognizer._latin_matches_khmer(khmer_text, match.group("name")):
            return None
        return match.start("name"), match.end("name")

    @staticmethod
    def _reverse_paired_latin_span(
        normalized: str, start: int, khmer_text: str
    ) -> tuple[int, int] | None:
        match = _REVERSE_PAIRED_LATIN_RE.search(normalized[:start])
        if match is None:
            return None
        if not KhmerPersonRecognizer._latin_matches_khmer(khmer_text, match.group("name")):
            return None
        return match.start("name"), match.end("name")

    def _labeled_latin_results(self, text: str, normalized: str, existing: list) -> list:
        results = []
        for match in _LABELED_LATIN_NAME_RE.finditer(normalized):
            start, end = match.start("name"), match.end("name")
            if any(not (end <= result.start or start >= result.end) for result in existing):
                continue
            if any(not (end <= result.start or start >= result.end) for result in results):
                continue
            results.append(
                self._make_result(
                    text,
                    self.ENTITY_TYPE,
                    start,
                    end,
                    self.labeled_latin_score,
                    normalized_value=normalized[start:end],
                    context_hit_flag=True,
                    extra={
                        "context_type": "label_latin",
                        "context_token": match.group("label").rstrip(" :៖"),
                        "token_count": len(normalized[start:end].split()),
                        "given_name_known": True,
                    },
                )
            )
        return results

    def _name_context(
        self,
        normalized: str,
        tokens: list[tuple[str, int, int]],
        index: int,
        last_result_last_index: int,
    ) -> tuple[str | None, str | None]:
        if index == 0 or index - 1 == last_result_last_index:
            return None, None
        previous_text = tokens[index - 1][0]
        previous_end = tokens[index - 1][2]
        if not self._context_gap_ok(normalized, previous_end, tokens[index][1]):
            return None, None
        if previous_text in self.honorifics:
            return "honorific", previous_text
        if previous_text.casefold() in self.labels:
            return "label", previous_text
        return None, None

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
            if not self._same_line_gap(normalized, tokens[index][2], tokens[index + 1][1]):
                index += 1
                continue

            context_type, context_token = self._name_context(
                normalized, tokens, index, last_result_last_index
            )
            given_known = next_token in self.given_names and next_token not in self.stoplist
            if not given_known:
                if context_type is None:
                    index += 1
                    continue
                if next_token in self.stoplist or not self._looks_like_unknown_given_name(
                    next_token
                ):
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

            if context_type == "honorific":
                score = self.honorific_score
            elif context_type == "label":
                score = self.label_score
            else:
                score = self.bare_score
            if not given_known:
                score -= self.unknown_given_penalty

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
                        "given_name_known": given_known,
                    },
                )
            )
            khmer_name = normalized[start:end]
            latin_spans = []
            paired_span = self._paired_latin_span(normalized, end, khmer_name)
            if paired_span is not None:
                latin_spans.append(paired_span)
            reverse_span = self._reverse_paired_latin_span(normalized, start, khmer_name)
            if reverse_span is not None and reverse_span not in latin_spans:
                latin_spans.append(reverse_span)
            for latin_start, latin_end in latin_spans:
                if any(
                    not (latin_end <= result.start or latin_start >= result.end)
                    for result in results
                ):
                    continue
                results.append(
                    self._make_result(
                        text,
                        self.ENTITY_TYPE,
                        latin_start,
                        latin_end,
                        self.paired_latin_score,
                        normalized_value=normalized[latin_start:latin_end],
                        context_hit_flag=True,
                        extra={
                            "context_type": "paired_latin",
                            "context_token": khmer_name,
                            "token_count": len(normalized[latin_start:latin_end].split()),
                            "given_name_known": True,
                        },
                    )
                )
            last_result_last_index = last_index
            index = last_index + 1
        results.extend(self._labeled_latin_results(text, normalized, results))
        return results
