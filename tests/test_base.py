from presidio_analyzer import RecognizerResult

from khmer_pii.recognizers.base import (
    KhmerRegexRecognizer,
    normalize_text,
    resolve_overlaps,
)


class CodeRecognizer(KhmerRegexRecognizer):
    ENTITY_TYPE = "TEST_CODE"
    DEFAULT_PATTERNS = (r"(?<!\d)(?P<v>\d{4})(?!\d)",)

    def __init__(self, **kwargs):
        kwargs.setdefault("base_score", 0.5)
        kwargs.setdefault("context_boost", 0.1)
        kwargs.setdefault("conflict_penalty", 0.2)
        kwargs.setdefault("positive_context", ["លេខ"])
        kwargs.setdefault("conflicting_context", ["ថ្ងៃ"])
        super().__init__(**kwargs)


def test_normalize_text_preserves_length_and_offsets():
    text = "០១២\u200b៣៤៥\u2060៦៧៨"
    normalized = normalize_text(text)
    assert len(normalized) == len(text)
    assert normalized == "012 345 678"


def test_regex_recognizer_base_score_without_context():
    results = CodeRecognizer().analyze("1234", [])
    assert len(results) == 1
    result = results[0]
    assert result.score == 0.5
    assert result.recognition_metadata["context_hit"] is False
    assert result.recognition_metadata["conflict_hit"] is False
    assert result.recognition_metadata["normalized_value"] == "1234"
    assert result.recognition_metadata["recognizer_name"] == "CodeRecognizer"
    assert result.recognition_metadata["is_score_enhanced_by_context"] is True
    assert result.analysis_explanation is not None


def test_regex_recognizer_context_boost_and_conflict_penalty():
    boosted = CodeRecognizer().analyze("លេខ 1234", [])
    assert len(boosted) == 1
    assert boosted[0].score == 0.6
    assert boosted[0].recognition_metadata["context_hit"] is True

    penalized = CodeRecognizer().analyze("ថ្ងៃ 1234", [])
    assert len(penalized) == 1
    assert penalized[0].score == 0.3
    assert penalized[0].recognition_metadata["conflict_hit"] is True

    both = CodeRecognizer().analyze("លេខ 1234 ថ្ងៃ", [])
    assert len(both) == 1
    assert both[0].score == 0.4


def test_regex_recognizer_respects_entities_filter_and_empty_text():
    assert CodeRecognizer().analyze("1234", ["OTHER"]) == []
    assert CodeRecognizer().analyze("", []) == []


def test_regex_recognizer_span_slices_exact_text():
    text = "លេខ ១២៣៤"
    results = CodeRecognizer().analyze(text, [])
    assert len(results) == 1
    assert text[results[0].start : results[0].end] == "១២៣៤"


def test_resolve_overlaps_exact_duplicates():
    winner = RecognizerResult("EMAIL_ADDRESS", 0, 5, 0.8, recognition_metadata={})
    loser = RecognizerResult("PHONE_NUMBER", 0, 5, 0.6, recognition_metadata={})
    resolved = resolve_overlaps([loser, winner])
    assert len(resolved) == 1
    assert resolved[0].entity_type == "EMAIL_ADDRESS"
    assert resolved[0].score == 0.8
    assert resolved[0].recognition_metadata["competing_types"] == ["PHONE_NUMBER"]


def test_resolve_overlaps_same_type_partial_keeps_higher_score():
    low = RecognizerResult("PERSON", 0, 6, 0.5, recognition_metadata={})
    high = RecognizerResult("PERSON", 4, 10, 0.8, recognition_metadata={})
    resolved = resolve_overlaps([low, high])
    assert len(resolved) == 1
    assert resolved[0].start == 4
    assert resolved[0].score == 0.8


def test_resolve_overlaps_same_type_tie_keeps_longer_span():
    short = RecognizerResult("PERSON", 2, 6, 0.5, recognition_metadata={})
    longer = RecognizerResult("PERSON", 0, 8, 0.5, recognition_metadata={})
    resolved = resolve_overlaps([short, longer])
    assert len(resolved) == 1
    assert resolved[0].start == 0
    assert resolved[0].end == 8


def test_resolve_overlaps_different_types_keeps_both_and_notes_overlap():
    first = RecognizerResult("PERSON", 0, 6, 0.7, recognition_metadata={})
    second = RecognizerResult("ADDRESS", 4, 10, 0.5, recognition_metadata={})
    resolved = resolve_overlaps([first, second])
    assert len(resolved) == 2
    assert resolved[0].recognition_metadata["overlaps"] == [
        {"type": "ADDRESS", "start": 4, "end": 10}
    ]
    assert resolved[1].recognition_metadata["overlaps"] == [
        {"type": "PERSON", "start": 0, "end": 6}
    ]


def test_resolve_overlaps_sorts_by_start():
    later = RecognizerResult("PERSON", 10, 12, 0.5, recognition_metadata={})
    earlier = RecognizerResult("PERSON", 0, 2, 0.5, recognition_metadata={})
    resolved = resolve_overlaps([later, earlier])
    assert [item.start for item in resolved] == [0, 10]


def test_resolve_overlaps_empty():
    assert resolve_overlaps([]) == []
