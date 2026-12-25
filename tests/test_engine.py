import pytest
from presidio_analyzer import AnalyzerEngine, RecognizerRegistry

from khmer_pii import analyze, build_analyzer, build_bilingual_analyzer, get_recognizers
from khmer_pii.bilingual import BilingualAnalyzer
from khmer_pii.engine import MAX_TEXT_LENGTH, BlankEnglishNlpEngine, KhmerNlpEngine
from khmer_pii.recognizers import KhmerPhoneRecognizer


def test_khmer_engine_is_blank_and_model_free():
    analyzer = build_analyzer("khmer")
    assert isinstance(analyzer.nlp_engine, KhmerNlpEngine)
    assert analyzer.nlp_engine.get_supported_languages() == ["km"]
    doc = analyzer.nlp_engine.nlp["km"]("សួស្តី")
    assert [token.text for token in doc] == ["សួស្តី"]
    assert list(doc.ents) == []


def test_khmer_analyzer_returns_results_for_language_km():
    analyzer = build_analyzer("khmer")
    results = analyzer.analyze(text="ទូរសព្ទ 012 345 678", language="km")
    assert any(result.entity_type == "PHONE_NUMBER" for result in results)


def test_blank_engines_raise_spacy_max_length():
    khmer = build_analyzer("khmer")
    english = build_analyzer("english")
    assert khmer.nlp_engine.nlp["km"].max_length == MAX_TEXT_LENGTH
    assert english.nlp_engine.nlp["en"].max_length == MAX_TEXT_LENGTH
    assert MAX_TEXT_LENGTH > 1_000_000
    assert analyze("x" * 1_000_001) == []


def test_english_profile_uses_blank_engine_without_downloads():
    analyzer = build_analyzer("english")
    assert isinstance(analyzer.nlp_engine, BlankEnglishNlpEngine)
    results = analyze("Passport: P1234567", profile="english")
    assert [(r.entity_type, r.start, r.end) for r in results] == [("KH_PASSPORT", 10, 18)]


def test_english_profile_includes_stock_email():
    results = analyze("Contact a@b.com", profile="english")
    assert any(result.entity_type == "EMAIL_ADDRESS" for result in results)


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


def test_import_does_not_shadow_stock_presidio_recognizers():
    analyzer = AnalyzerEngine(nlp_engine=BlankEnglishNlpEngine(), supported_languages=["en"])
    phone_classes = [
        type(recognizer)
        for recognizer in analyzer.registry.recognizers
        if type(recognizer).__name__ == "PhoneRecognizer"
    ]
    assert phone_classes
    assert all(not cls.__module__.startswith("khmer_pii") for cls in phone_classes)


def test_pack_results_survive_presidio_default_context_enhancer():
    registry = RecognizerRegistry(
        recognizers=[KhmerPhoneRecognizer(supported_language="en")],
        supported_languages=["en"],
    )
    analyzer = AnalyzerEngine(
        registry=registry,
        nlp_engine=BlankEnglishNlpEngine(),
        supported_languages=["en"],
    )
    results = analyzer.analyze(text="Phone: 012 345 678", language="en")
    assert len(results) == 1
    result = results[0]
    assert result.entity_type == "PHONE_NUMBER"
    assert result.score == 0.85
    assert result.recognition_metadata["is_score_enhanced_by_context"] is True
