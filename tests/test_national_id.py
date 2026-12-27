import pytest

from khmer_pii import analyze
from khmer_pii.recognizers.national_id import KhmerNationalIdRecognizer


def test_national_id_nine_digits_with_context():
    text = "អត្តសញ្ញាណប័ណ្ណលេខ 023456789"
    results = KhmerNationalIdRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert result.entity_type == "KH_NATIONAL_ID"
    assert text[result.start : result.end] == "023456789"
    assert result.score == 0.85
    assert result.recognition_metadata["length"] == 9
    assert result.recognition_metadata["phone_conflict"] is False


def test_national_id_nine_digits_no_context():
    text = "023456789"
    results = KhmerNationalIdRecognizer().analyze(text, [])
    assert len(results) == 1
    assert results[0].score == 0.45
    assert results[0].recognition_metadata["context_hit"] is False


def test_national_id_valid_phone_number_is_penalized():
    text = "អត្តសញ្ញាណប័ណ្ណលេខ 012345678"
    results = KhmerNationalIdRecognizer().analyze(text, [])
    assert len(results) == 1
    assert results[0].score == 0.75
    assert results[0].recognition_metadata["phone_conflict"] is True


def test_national_id_ten_digits_requires_context():
    assert KhmerNationalIdRecognizer().analyze("0134567890", []) == []
    text = "លេខអត្តសញ្ញាណ 0134567890"
    results = KhmerNationalIdRecognizer().analyze(text, [])
    assert len(results) == 1
    assert results[0].score == 0.70
    assert results[0].recognition_metadata["length"] == 10
    assert results[0].recognition_metadata["validated"] is False


def test_national_id_accepted_lengths_are_configurable():
    recognizer = KhmerNationalIdRecognizer(accepted_lengths=(9,))
    assert recognizer.analyze("លេខអត្តសញ្ញាណ 0134567890", []) == []


def test_national_id_khmer_digits_and_boundaries():
    text = "អត្តសញ្ញាណប័ណ្ណលេខ ០២៣៤៥៦៧៨៩"
    results = KhmerNationalIdRecognizer().analyze(text, [])
    assert len(results) == 1
    assert text[results[0].start : results[0].end] == "០២៣៤៥៦៧៨៩"
    assert results[0].recognition_metadata["normalized_value"] == "023456789"
    assert KhmerNationalIdRecognizer().analyze("12345678", []) == []
    assert KhmerNationalIdRecognizer().analyze("12345678901", []) == []


def test_national_id_grouped_with_spaces():
    text = "អត្តសញ្ញាណប័ណ្ណលេខ 023 456 789"
    results = KhmerNationalIdRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == "023 456 789"
    assert result.recognition_metadata["normalized_value"] == "023456789"
    assert result.recognition_metadata["length"] == 9
    assert result.score == 0.85


def test_national_id_grouped_with_joiners_preserves_offsets():
    text = "អត្តសញ្ញាណប័ណ្ណលេខ ០២៣\u200b៤៥៦\u2060៧៨៩"
    results = KhmerNationalIdRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == "០២៣\u200b៤៥៦\u2060៧៨៩"
    assert result.recognition_metadata["normalized_value"] == "023456789"
    assert result.end - result.start == len("០២៣\u200b៤៥៦\u2060៧៨៩")


def test_national_id_overlong_with_label_context():
    text = "អត្តសញ្ញាណប័ណ្ណលេខ៖ ០១០៩៥០០០១២៣៤"
    results = KhmerNationalIdRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == "០១០៩៥០០០១២៣៤"
    assert result.score == 0.70
    assert result.recognition_metadata["length"] == 12
    assert result.recognition_metadata["labeled_overlong"] is True


def test_national_id_overlong_requires_label_context_and_no_conflict():
    recognizer = KhmerNationalIdRecognizer()
    assert recognizer.analyze("០១០៩៥០០០១២៣៤", []) == []
    assert recognizer.analyze("123456789012", []) == []
    assert recognizer.analyze("គណនី ០១០៩៥០០០១២៣៤", []) == []


def test_national_id_rejects_overlong_grouped_run():
    recognizer = KhmerNationalIdRecognizer()
    assert recognizer.analyze("123-023 456 789", []) == []
    assert recognizer.analyze("012 345 678 901", []) == []
    assert recognizer.analyze("012 345 678 90", []) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("អត្តសញ្ញាណប័ណ្ណលេខ 023 456 789 12", "023 456 789"),
        ("អត្តសញ្ញាណប័ណ្ណលេខ 023 456 789 01", "023 456 789"),
        ("023-456-789 01", "023-456-789"),
        ("អត្តសញ្ញាណប័ណ្ណលេខ 023-456-789 2", "023-456-789"),
        ("អត្តសញ្ញាណប័ណ្ណលេខ 012-345-678 01", "012-345-678"),
        ("អត្តសញ្ញាណប័ណ្ណលេខ 023 456 789 2024", "023 456 789"),
    ],
)
def test_national_id_trailing_short_or_year_token_stops_at_valid_span(text, expected):
    results = KhmerNationalIdRecognizer().analyze(text, [])
    assert len(results) == 1
    assert text[results[0].start : results[0].end] == expected


def test_national_id_formatted_with_context_is_labeled_national_id():
    text = "អត្តសញ្ញាណប័ណ្ណលេខ 023-456-789 2"
    results = analyze(text)
    assert len(results) == 1
    result = results[0]
    assert result.entity_type == "KH_NATIONAL_ID"
    assert text[result.start : result.end] == "023-456-789"


@pytest.mark.parametrize(
    "text",
    [
        "០០១ ០២ ២០២៦",
        "001 02 2026",
        "file 012/34/5678.bin",
    ],
)
def test_national_id_rejects_date_and_filename_like_groups(text):
    assert KhmerNationalIdRecognizer().analyze(text, []) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("លេខអត្តសញ្ញាណ 123456789 12", ["123456789"]),
        ("123456789. 2", ["123456789"]),
        ("123456789 2024", ["123456789"]),
        ("លេខអត្តសញ្ញាណ 123456789 123456789", ["123456789", "123456789"]),
        (
            "លេខអត្តសញ្ញាណ 123 456 789 123 456 789",
            ["123 456 789", "123 456 789"],
        ),
        ("2024 123456789", ["123456789"]),
    ],
)
def test_national_id_splits_adjacent_tokens_and_ignores_neighbors(text, expected):
    results = KhmerNationalIdRecognizer().analyze(text, [])
    assert [text[result.start : result.end] for result in results] == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("អត្តសញ្ញាណប័ណ្ណលេខ 023-456-789", "023-456-789"),
        ("អត្តសញ្ញាណប័ណ្ណលេខ 023.456.789", "023.456.789"),
        ("អត្តសញ្ញាណប័ណ្ណលេខ 023/456/789", "023/456/789"),
    ],
)
def test_national_id_grouped_separator_formats(text, expected):
    results = KhmerNationalIdRecognizer().analyze(text, [])
    assert len(results) == 1
    assert text[results[0].start : results[0].end] == expected
    assert results[0].recognition_metadata["normalized_value"] == "023456789"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("អត្តសញ្ញាណប័ណ្ណលេខ 023 4567 89", "023 4567 89"),
        ("0234 567 89", "0234 567 89"),
        ("(023)456 789", "(023)456 789"),
    ],
)
def test_national_id_short_and_parenthesized_groups(text, expected):
    results = KhmerNationalIdRecognizer().analyze(text, [])
    assert len(results) == 1
    assert text[results[0].start : results[0].end] == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("12 34 56 78 90", "12 34 56 78 90"),
        ("12 34 56 78 9", "12 34 56 78 9"),
        ("01 23 45 67 89", "01 23 45 67 89"),
        ("01 23 45 67 8", "01 23 45 67 8"),
    ],
)
def test_national_id_five_group_9_and_10_digit_formats(text, expected):
    full = f"អត្តសញ្ញាណប័ណ្ណលេខ {text}"
    results = KhmerNationalIdRecognizer().analyze(full, [])
    assert len(results) == 1
    assert full[results[0].start : results[0].end] == expected
    analyzed = analyze(full)
    assert len(analyzed) == 1
    assert analyzed[0].entity_type == "KH_NATIONAL_ID"
    assert full[analyzed[0].start : analyzed[0].end] == expected


def test_national_id_zero_prefixed_five_group_with_context_redacts_as_nid():
    from presidio_anonymizer.entities import OperatorConfig

    from khmer_pii import redact

    text = "អត្តសញ្ញាណប័ណ្ណលេខ 01 23 45 67 89"
    result = redact(
        text,
        operators={
            "KH_NATIONAL_ID": OperatorConfig("redact"),
            "DEFAULT": OperatorConfig("keep"),
        },
    )
    assert "01 23 45 67 89" not in result.text


def test_national_id_rejects_parenthesized_value_followed_by_letter():
    assert KhmerNationalIdRecognizer().analyze("(123456789)abc", []) == []


def test_national_id_zero_prefixed_formatted_wins_over_phone_with_context():
    for text in [
        "អត្តសញ្ញាណប័ណ្ណលេខ 023-456-789",
        "អត្តសញ្ញាណប័ណ្ណលេខ 012-345-678",
    ]:
        results = analyze(text)
        assert len(results) == 1
        result = results[0]
        assert result.entity_type == "KH_NATIONAL_ID"
        assert text[result.start : result.end] == text.split()[-1]


def test_national_id_rejects_date_like_groups():
    recognizer = KhmerNationalIdRecognizer()
    assert recognizer.analyze("អត្តសញ្ញាណប័ណ្ណលេខ 31/01/2026", []) == []


def test_national_id_fourteen_digits_with_label_context():
    text = "អត្តសញ្ញាណប័ណ្ណលេខ៖ ០១២០៩៨០០១២៣៤៥៦"
    results = KhmerNationalIdRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == "០១២០៩៨០០១២៣៤៥៦"
    assert result.recognition_metadata["length"] == 14
    assert result.recognition_metadata["labeled_overlong"] is True
