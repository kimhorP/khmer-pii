import pytest

from khmer_pii.recognizers.base import normalize_text
from khmer_pii.recognizers.phone import KhmerPhoneRecognizer, validate_phone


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


@pytest.mark.parametrize(
    "text",
    [
        "020 212 555 5555",
        "012-345-678-90",
        "012 345 678 90",
        "012 345 678 901",
        "01234567890",
        "012/345.678-90",
        "Tel0123456789",
        "012345678abc",
        "123-012 345 678",
        "012 345 678 90abc",
    ],
)
def test_phone_rejects_overlong_or_partial_numeric_runs(text):
    assert KhmerPhoneRecognizer().analyze(text, []) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "ទូរសព្ទ 012 345 678 012 345 679",
            ["012 345 678", "012 345 679"],
        ),
        (
            "012 345 678\t012 345 679",
            ["012 345 678", "012 345 679"],
        ),
        (
            "012/345/678 012/345/679",
            ["012/345/678", "012/345/679"],
        ),
        (
            "012 345 678/012 345 679",
            ["012 345 678", "012 345 679"],
        ),
    ],
)
def test_phone_adjacent_numbers_are_split_not_rejected(text, expected):
    results = KhmerPhoneRecognizer().analyze(text, [])
    assert [text[result.start : result.end] for result in results] == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ផ្ទះលេខ ១២ 012 345 678", "012 345 678"),
        ("2026 012 345 678", "012 345 678"),
        ("12/24/2026 012 345 678", "012 345 678"),
        ("2 - 012 345 678", "012 345 678"),
        ("2. 012 345 678", "012 345 678"),
        ("012 345 678 12 ដុល្លារ", "012 345 678"),
        ("ទូរសព្ទ 012 345 678. 2024", "012 345 678"),
        ("ទូរសព្ទ 012 345 678. 20", "012 345 678"),
        ("ទូរសព្ទ 012 345 678 / 2024", "012 345 678"),
        ("ទូរសព្ទ 012 345 678 - 2024", "012 345 678"),
        ("012 345 678. 2 items", "012 345 678"),
        ("012 345 678 12", "012 345 678"),
        ("ទូរសព្ទ 012 345 678 2024", "012 345 678"),
        ("ទូរសព្ទ 012 345 678.2024", "012 345 678"),
        ("012345678 2", "012345678"),
        ("ទូរសព្ទ 012 345 678 12", "012 345 678"),
        ("012 345 678 2", "012 345 678"),
        ("ទូរសព្ទ 012 345 678 (2024)", "012 345 678"),
        ("+855 12 345 678 2024", "+855 12 345 678"),
        ("2026-012 345 678", "012 345 678"),
        ("2026/012 345 678", "012 345 678"),
    ],
)
def test_phone_handles_adjacent_prefixes_and_trailing_tokens(text, expected):
    results = KhmerPhoneRecognizer().analyze(text, [])
    assert [text[result.start : result.end] for result in results] == [expected]


@pytest.mark.parametrize(
    "text",
    [
        "ទូរសព្ទ 01/02/2026 1",
        "file 012/34/5678.bin",
        "001 02 2026",
    ],
)
def test_phone_rejects_date_like_and_filename_like_groups(text):
    assert KhmerPhoneRecognizer().analyze(text, []) == []


def test_phone_rejects_parenthesized_value_followed_by_letter():
    assert KhmerPhoneRecognizer().analyze("(012345678)abc", []) == []
    assert KhmerPhoneRecognizer().analyze("(012)345 678", []) != []


def test_phone_and_national_recognizers_scale_linearly_for_many_tokens():
    import time

    phone_text = "012 345 678, " * 10000
    started = time.perf_counter()
    phone_small = KhmerPhoneRecognizer().analyze("012 345 678, " * 2000, [])
    phone_small_elapsed = time.perf_counter() - started
    assert len(phone_small) == 2000

    started = time.perf_counter()
    phone_results = KhmerPhoneRecognizer().analyze(phone_text, [])
    phone_elapsed = time.perf_counter() - started
    assert len(phone_results) == 10000
    assert phone_elapsed < 10.0
    assert phone_elapsed < max(phone_small_elapsed * 20.0, 3.0)

    from khmer_pii.recognizers.national_id import KhmerNationalIdRecognizer

    id_text = "123456789 " * 10000
    started = time.perf_counter()
    id_results = KhmerNationalIdRecognizer().analyze(id_text, [])
    id_elapsed = time.perf_counter() - started
    assert len(id_results) == 10000
    assert id_elapsed < 6.0

    started = time.perf_counter()
    assert KhmerPhoneRecognizer().analyze("0 " * 500_000, []) == []
    assert time.perf_counter() - started < 5.0

    from khmer_pii import analyze

    started = time.perf_counter()
    assert analyze("0 " * 500_000) == []
    assert time.perf_counter() - started < 5.0


def test_phone_023_landline_keeps_lower_invalid_score():
    valid, normalized = validate_phone("023 456 789")
    assert valid is False
    assert normalized == "023456789"
    results = KhmerPhoneRecognizer().analyze("ទូរសព្ទ 023 456 789", [])
    assert len(results) == 1
    assert results[0].score == 0.55
    assert results[0].recognition_metadata["validated"] is False


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("(012) 345 678", "(012) 345 678"),
        ("(+855) 12 345 678", "(+855) 12 345 678"),
        ("012/345/678", "012/345/678"),
        ("012-345/678", "012-345/678"),
        ("012.345.678", "012.345.678"),
        ("012  345  678", "012  345  678"),
        ("012 34 56 78", "012 34 56 78"),
        ("012-34-56-78", "012-34-56-78"),
        ("(012) 34 56 78", "(012) 34 56 78"),
        ("012 3456 78", "012 3456 78"),
        ("012 345 67 8", "012 345 67 8"),
        ("+855 12 34 56 78", "+855 12 34 56 78"),
        ("+855-12-34-56-78", "+855-12-34-56-78"),
        ("(012)345 678", "(012)345 678"),
        ("(012)345-678", "(012)345-678"),
        ("(+855)12345678", "(+855)12345678"),
    ],
)
def test_phone_common_formats_match_full_span(text, expected):
    results = KhmerPhoneRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == expected
    assert result.recognition_metadata["validated"] is True
    assert result.recognition_metadata["normalized_value"] == "+85512345678"


def test_phone_parenthesized_023_format_matches_span():
    text = "(023)456 789"
    results = KhmerPhoneRecognizer().analyze(text, [])
    assert len(results) == 1
    assert text[results[0].start : results[0].end] == text
    assert results[0].recognition_metadata["validated"] is False


def test_phone_ten_digit_grouped_format_matches():
    text = "012 345 67 89"
    results = KhmerPhoneRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == text
    assert result.recognition_metadata["normalized_value"] == "+855123456789"


def test_phone_matches_after_separated_label():
    text = "tel 023 456 789"
    results = KhmerPhoneRecognizer().analyze(text, [])
    assert len(results) == 1
    assert text[results[0].start : results[0].end] == "023 456 789"


def test_phone_double_spaces_with_khmer_digits_and_joiners():
    text = "ទូរសព្ទ ០១២\u200b\u2060៣៤៥  ៦៧៨"
    results = KhmerPhoneRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == "០១២\u200b\u2060៣៤៥  ៦៧៨"
    assert result.recognition_metadata["normalized_value"] == "+85512345678"
