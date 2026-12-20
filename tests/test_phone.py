from khmer_pii.recognizers.base import normalize_text
from khmer_pii.recognizers.phone import KhmerPhoneRecognizer


def test_phone_with_context_is_validated():
    text = "ទូរសព្ទ 012 345 678"
    results = KhmerPhoneRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert result.entity_type == "PHONE_NUMBER"
    assert text[result.start : result.end] == "012 345 678"
    assert result.score == 0.85
    assert result.recognition_metadata["validated"] is True
    assert result.recognition_metadata["normalized_value"] == "+85512345678"
    assert result.recognition_metadata["context_hit"] is True


def test_phone_without_context_uses_base_score():
    text = "012 345 678"
    results = KhmerPhoneRecognizer().analyze(text, [])
    assert len(results) == 1
    assert results[0].score == 0.75
    assert results[0].recognition_metadata["context_hit"] is False


def test_phone_invalid_format_is_kept_at_lower_score():
    text = "ទូរសព្ទ 000 000 000"
    results = KhmerPhoneRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == "000 000 000"
    assert result.recognition_metadata["validated"] is False
    assert result.score == 0.55


def test_phone_conflicting_context_penalizes():
    text = "គណនី 012 345 678"
    results = KhmerPhoneRecognizer().analyze(text, [])
    assert len(results) == 1
    assert results[0].score == 0.55
    assert results[0].recognition_metadata["conflict_hit"] is True


def test_phone_khmer_digits_normalized_with_offsets():
    text = "ទូរសព្ទ ០១២ ៣៤៥ ៦៧៨"
    results = KhmerPhoneRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == "០១២ ៣៤៥ ៦៧៨"
    assert result.recognition_metadata["normalized_value"] == "+85512345678"
    assert result.score == 0.85


def test_phone_zero_width_space_separator():
    text = "ទូរសព្ទ 012\u200b345\u200b678"
    results = KhmerPhoneRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == "012\u200b345\u200b678"
    assert result.recognition_metadata["normalized_value"] == "+85512345678"
    assert len(text) == len(normalize_text(text))


def test_phone_boundaries_reject_embedded_digits():
    assert KhmerPhoneRecognizer().analyze("abc012345678", []) == []
    assert KhmerPhoneRecognizer().analyze("012345678abc", []) == []
    assert KhmerPhoneRecognizer().analyze("001234567890123456", []) == []


def test_phone_empty_text():
    assert KhmerPhoneRecognizer().analyze("", []) == []
