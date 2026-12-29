import pytest

from khmer_pii import (
    RecognizerResult,
    analyze,
    build_analyzer,
    build_bilingual_analyzer,
    get_recognizers,
)
from khmer_pii.analyzer import AnalyzerEngine
from khmer_pii.bilingual import BilingualAnalyzer
from khmer_pii.profiles import MAX_TEXT_LENGTH
from khmer_pii.recognizers.email import KhmerEmailRecognizer


def test_khmer_analyzer_returns_results_for_language_km():
    analyzer = build_analyzer("khmer")
    assert isinstance(analyzer, AnalyzerEngine)
    results = analyzer.analyze(text="ទូរសព្ទ 012 345 678", language="km")
    assert any(result.entity_type == "PHONE_NUMBER" for result in results)


def test_max_text_length_lives_in_profiles():
    assert MAX_TEXT_LENGTH == 5_000_000
    assert MAX_TEXT_LENGTH > 1_000_000


def test_khmer_profile_ignores_spacy_model():
    analyzer = build_analyzer("khmer", spacy_model="not_a_real_model_xyz")
    results = analyzer.analyze(text="ទូរសព្ទ 012 345 678", language="km")
    assert any(result.entity_type == "PHONE_NUMBER" for result in results)


def test_english_profile_works_without_downloads():
    results = analyze("Passport: P1234567", profile="english")
    assert [(r.entity_type, r.start, r.end) for r in results] == [("KH_PASSPORT", 10, 18)]


def test_english_profile_includes_pack_email_recognizer():
    analyzer = build_analyzer("english")
    email_recognizers = [
        recognizer
        for recognizer in analyzer.registry.recognizers
        if isinstance(recognizer, KhmerEmailRecognizer)
    ]
    assert len(email_recognizers) == 1
    assert email_recognizers[0].supported_language == "en"
    results = analyze("Contact a@b.com", profile="english")
    assert any(result.entity_type == "EMAIL_ADDRESS" for result in results)


def test_khmer_profile_includes_pack_email_recognizer():
    analyzer = build_analyzer("khmer")
    email_recognizers = [
        recognizer
        for recognizer in analyzer.registry.recognizers
        if isinstance(recognizer, KhmerEmailRecognizer)
    ]
    assert len(email_recognizers) == 1
    assert email_recognizers[0].supported_language == "km"


def test_english_profile_with_spacy_model_uses_recognizer(monkeypatch):
    calls = []
    instances = []

    class FakeSpacyNerRecognizer:
        def __init__(self, model=None, **kwargs):
            calls.append(model)
            self.model = model
            self.supported_language = "en"
            self.supported_entities = ["PERSON"]
            instances.append(self)

        def get_supported_entities(self):
            return list(self.supported_entities)

        def analyze(self, text, entities, nlp_artifacts=None):
            if entities and "PERSON" not in entities:
                return []
            return [
                RecognizerResult(
                    "PERSON",
                    0,
                    4,
                    0.85,
                    recognition_metadata={"recognizer_name": "FakeSpacyNer", "language": "en"},
                )
            ]

    monkeypatch.setattr("khmer_pii.profiles.SpacyNerRecognizer", FakeSpacyNerRecognizer)
    analyzer = build_analyzer("english", spacy_model="fake_model")
    assert calls == ["fake_model"]
    assert len(instances) == 1
    results = analyzer.analyze(text="Dara 012345678", language="en")
    assert any(result.entity_type == "PERSON" for result in results)
    assert any(result.entity_type == "PHONE_NUMBER" for result in results)


def test_get_recognizers_profiles():
    khmer = get_recognizers("khmer")
    assert any(type(r).__name__ == "KhmerPersonRecognizer" for r in khmer)
    assert all(r.supported_language == "km" for r in khmer)
    english = get_recognizers("english")
    assert not any(type(r).__name__ == "KhmerPersonRecognizer" for r in english)
    assert all(r.supported_language == "en" for r in english)


def test_get_recognizers_bilingual_raises_pointer():
    with pytest.raises(ValueError, match="build_bilingual_analyzer"):
        get_recognizers("bilingual")


def test_build_analyzer_bilingual_raises_pointer():
    with pytest.raises(ValueError, match="build_bilingual_analyzer"):
        build_analyzer("bilingual")


def test_build_bilingual_analyzer_returns_wrapper():
    analyzer = build_bilingual_analyzer()
    assert isinstance(analyzer, BilingualAnalyzer)
    assert analyzer.english_analyzer is None


def test_unknown_profile_raises_listing_profiles():
    with pytest.raises(ValueError, match="khmer"):
        analyze("សួស្តី", profile="french")


def test_non_string_text_raises_type_error():
    with pytest.raises(TypeError):
        analyze(123)


@pytest.mark.parametrize("profile", ["khmer", "english", "bilingual"])
def test_analyze_rejects_text_over_max_length(monkeypatch, profile):
    from khmer_pii import profiles

    monkeypatch.setattr(profiles, "MAX_TEXT_LENGTH", 5)
    with pytest.raises(ValueError, match="exceeds maximum"):
        analyze("123456", profile=profile)
    assert analyze("a" * 5, profile=profile) == []


def test_direct_analyzer_enforces_max_text_length():
    oversized = "x" * (MAX_TEXT_LENGTH + 1)
    khmer_analyzer = build_analyzer("khmer")
    with pytest.raises(ValueError, match=f"exceeds maximum of {MAX_TEXT_LENGTH} characters"):
        khmer_analyzer.analyze(text=oversized, language="km")

    analyzer = AnalyzerEngine()
    with pytest.raises(ValueError, match=f"exceeds maximum of {MAX_TEXT_LENGTH} characters"):
        analyzer.analyze(text=oversized, language="en")
    assert analyzer.analyze(text="x" * MAX_TEXT_LENGTH, language="en") == []


def test_direct_analyzer_rejects_non_string_text():
    analyzer = AnalyzerEngine()
    with pytest.raises(TypeError, match=r"text must be a string, got int"):
        analyzer.analyze(text=123, language="en")


def test_bilingual_analyzer_direct_rejects_text_over_max_length(monkeypatch):
    from khmer_pii import profiles

    monkeypatch.setattr(profiles, "MAX_TEXT_LENGTH", 5)
    analyzer = build_bilingual_analyzer()
    with pytest.raises(TypeError):
        analyzer.analyze(123)
    with pytest.raises(ValueError, match="exceeds maximum"):
        analyzer.analyze("123456")
    assert analyzer.analyze("a" * 5) == []


def test_empty_or_whitespace_text_returns_empty_list():
    assert analyze("") == []
    assert analyze("   \n\t ") == []


def test_entities_filter():
    text = "ទូរសព្ទ 012 345 678 និង លោក សុខ ដារា"
    results = analyze(text, entities=["PHONE_NUMBER"])
    assert results
    assert all(result.entity_type == "PHONE_NUMBER" for result in results)


def test_english_analyzer_is_ignored_for_non_bilingual_profiles():
    class ExplodingAnalyzer:
        def analyze(self, *args, **kwargs):
            raise AssertionError("should not be called")

    results = analyze("ទូរសព្ទ 012 345 678", profile="khmer", english_analyzer=ExplodingAnalyzer())
    assert results
