import re

from presidio_analyzer import RecognizerResult

from khmer_pii import analyze
from khmer_pii.bilingual import BilingualAnalyzer, build_latin_view

KHMER_CLASS = re.compile(r"[\u1780-\u17ff\u19e0-\u19ff]")


class FakeEnglishAnalyzer:
    """Stand-in for an English Presidio analyzer with a tiny Latin-name NER."""

    def __init__(self):
        self.seen_texts: list[str] = []

    def analyze(self, text, language=None, entities=None):
        self.seen_texts.append(text)
        results = []
        for match in re.finditer(r"\b[A-Z][a-z]+ [A-Z][a-z]+\b", text):
            results.append(
                RecognizerResult(
                    "PERSON",
                    match.start(),
                    match.end(),
                    0.85,
                    recognition_metadata={"recognizer_name": "fake_en_ner"},
                )
            )
        return results


def test_build_latin_view_preserves_length_and_offsets():
    text = "សួស្តី Dara 123, a@b.com!"
    view = build_latin_view(text)
    assert len(view) == len(text)
    assert not KHMER_CLASS.search(view)
    assert "Dara 123, a@b.com!" in view
    for index, char in enumerate(text):
        if not KHMER_CLASS.match(char):
            assert view[index] == char


def test_bilingual_khmer_only_text_never_shows_khmer_to_english_ner():
    fake = FakeEnglishAnalyzer()
    analyzer = BilingualAnalyzer(english_analyzer=fake)
    text = "លោក សុខ ដារា បានមក។"
    results = analyzer.analyze(text)
    assert len(fake.seen_texts) == 1
    assert not KHMER_CLASS.search(fake.seen_texts[0])
    assert [(r.entity_type, text[r.start : r.end]) for r in results] == [("PERSON", "សុខ ដារា")]
    assert results[0].recognition_metadata["language"] == "km"


def test_bilingual_mixed_text_returns_khmer_and_english_names():
    fake = FakeEnglishAnalyzer()
    analyzer = BilingualAnalyzer(english_analyzer=fake)
    text = "លោក សុខ ដារា និង Dara Sok បានមក។"
    results = analyzer.analyze(text)
    values = [(r.entity_type, text[r.start : r.end]) for r in results]
    assert ("PERSON", "សុខ ដារា") in values
    assert ("PERSON", "Dara Sok") in values

    english_results = [r for r in results if r.recognition_metadata.get("language") == "en"]
    assert len(english_results) == 1
    assert english_results[0].start == text.index("Dara Sok")
    assert english_results[0].end == text.index("Dara Sok") + len("Dara Sok")


def test_bilingual_filters_english_results_without_latin_letters():
    class NoisyEnglishAnalyzer:
        def analyze(self, text, language=None, entities=None):
            return [
                RecognizerResult("PERSON", 0, 4, 0.9, recognition_metadata={}),
                RecognizerResult("PERSON", text.index("Bob"), text.index("Bob") + 3, 0.8),
            ]

    analyzer = BilingualAnalyzer(english_analyzer=NoisyEnglishAnalyzer())
    text = "លោក សុខ ដារា។ Bob"
    results = analyzer.analyze(text)
    english_values = [
        text[r.start : r.end] for r in results if r.recognition_metadata.get("language") == "en"
    ]
    assert english_values == ["Bob"]


def test_bilingual_without_english_analyzer_still_handles_structured_pii():
    text = "Passport P1234567 email a@b.com និង លោក សុខ ដារា"
    results = analyze(text, profile="bilingual")
    types = {r.entity_type for r in results}
    assert "KH_PASSPORT" in types
    assert "EMAIL_ADDRESS" in types
    assert "PERSON" in types


def test_bilingual_uses_supplied_english_analyzer():
    fake = FakeEnglishAnalyzer()
    text = "Dara Sok និង លោក សុខ ដារា"
    results = analyze(text, profile="bilingual", english_analyzer=fake)
    values = [text[r.start : r.end] for r in results]
    assert "Dara Sok" in values
    assert "សុខ ដារា" in values
