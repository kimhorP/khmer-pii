import pytest

from khmer_pii.recognizers.bank_account import KhmerBankAccountRecognizer


def test_bank_account_with_context():
    text = "គណនីលេខ 00123456"
    results = KhmerBankAccountRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert result.entity_type == "KH_BANK_ACCOUNT"
    assert text[result.start : result.end] == "00123456"
    assert result.score == 0.75
    assert result.recognition_metadata["length"] == 8


def test_bank_account_requires_context_by_default():
    assert KhmerBankAccountRecognizer().analyze("00123456", []) == []


def test_bank_account_requires_context_can_be_disabled():
    results = KhmerBankAccountRecognizer(requires_context=False).analyze("00123456", [])
    assert len(results) == 1
    assert results[0].score == 0.50


def test_bank_account_conflicting_context_penalizes():
    text = "គណនីលេខ 00123456 ដុល្លារ"
    results = KhmerBankAccountRecognizer().analyze(text, [])
    assert len(results) == 1
    assert results[0].score == 0.50
    assert results[0].recognition_metadata["conflict_hit"] is True


def test_bank_account_length_bounds():
    recognizer = KhmerBankAccountRecognizer()
    assert recognizer.analyze("គណនី 0012345", []) == []
    assert recognizer.analyze("គណនី 00123456789012345", []) == []
    assert len(recognizer.analyze("គណនី 0012345678901234", [])) == 1


def test_bank_account_khmer_digits_preserve_offsets():
    text = "គណនីលេខ ០០១២៣៤៥៦"
    results = KhmerBankAccountRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == "០០១២៣៤៥៦"
    assert result.recognition_metadata["normalized_value"] == "00123456"


def test_bank_account_zero_width_space_in_context():
    text = "គណនី\u200bលេខ 00123456"
    results = KhmerBankAccountRecognizer().analyze(text, [])
    assert len(results) == 1
    assert text[results[0].start : results[0].end] == "00123456"


def test_bank_account_grouped_with_spaces():
    text = "គណនីលេខ 0012 3456 7890"
    results = KhmerBankAccountRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == "0012 3456 7890"
    assert result.recognition_metadata["normalized_value"] == "001234567890"
    assert result.recognition_metadata["length"] == 12
    assert result.score == 0.75


def test_bank_account_grouped_with_joiners_preserves_offsets():
    text = "គណនីលេខ ០០១២\u200b៣៤៥៦\u2060៧៨៩០"
    results = KhmerBankAccountRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == "០០១២\u200b៣៤៥៦\u2060៧៨៩០"
    assert result.recognition_metadata["normalized_value"] == "001234567890"


def test_bank_account_rejects_overlong_grouped_run():
    recognizer = KhmerBankAccountRecognizer()
    assert recognizer.analyze("គណនីលេខ 0012 3456 7890 12345", []) == []
    assert recognizer.analyze("គណនីលេខ 123-0012 3456 7890", []) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("គណនីលេខ 00123456 12345678", ["00123456", "12345678"]),
        ("គណនីលេខ 00123456 12345", ["00123456"]),
        ("គណនី 2. 00123456", ["00123456"]),
        ("គណនីលេខ 00123456 2024", ["00123456"]),
    ],
)
def test_bank_account_splits_adjacent_tokens_and_handles_prefixes(text, expected):
    results = KhmerBankAccountRecognizer().analyze(text, [])
    assert [text[result.start : result.end] for result in results] == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("គណនីលេខ 0012-3456-7890", "0012-3456-7890"),
        ("គណនីលេខ 0012.3456.7890", "0012.3456.7890"),
        ("គណនីលេខ 0012/3456/7890", "0012/3456/7890"),
    ],
)
def test_bank_account_grouped_separator_formats(text, expected):
    results = KhmerBankAccountRecognizer().analyze(text, [])
    assert len(results) == 1
    assert text[results[0].start : results[0].end] == expected
    assert results[0].recognition_metadata["normalized_value"] == "001234567890"


def test_bank_account_multiple_grouped_accounts_share_field_context():
    text = "គណនីលេខ 0012 3456 7890 0012 3456 7890"
    results = KhmerBankAccountRecognizer().analyze(text, [])
    assert [text[result.start : result.end] for result in results] == [
        "0012 3456 7890",
        "0012 3456 7890",
    ]


def test_bank_account_rejects_date_like_groups():
    recognizer = KhmerBankAccountRecognizer()
    assert recognizer.analyze("គណនីលេខ 31/01/2026", []) == []
    assert recognizer.analyze("គណនីលេខ 31/01/2026/1", []) == []
    assert recognizer.analyze("គណនីលេខ 31/01/2026/1234", []) == []
    assert recognizer.analyze("គណនីលេខ 001 02 2026", []) == []
    assert recognizer.analyze("គណនីលេខ 012/34/5678.bin", []) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("គណនីលេខ 0012-3456-7890-2", "0012-3456-7890-2"),
        ("គណនីលេខ 0012.3456.7890.12", "0012.3456.7890.12"),
        ("គណនីលេខ 0012/3456/7890/123", "0012/3456/7890/123"),
        ("គណនីលេខ 0012 3456 7890 12", "0012 3456 7890 12"),
        ("គណនីលេខ 0012 3456 7890 1", "0012 3456 7890 1"),
        ("គណនីលេខ 0012 3456 7890 123", "0012 3456 7890 123"),
        ("គណនីលេខ 0012 3456 7890 1234", "0012 3456 7890 1234"),
        ("គណនីលេខ 0012 3456 7890 2024", "0012 3456 7890 2024"),
        ("គណនីលេខ 0012 3456 7890 12345", None),
    ],
)
def test_bank_account_grouped_13_to_16_digit_formats_cover_full_span(text, expected):
    results = KhmerBankAccountRecognizer().analyze(text, [])
    if expected is None:
        assert results == []
    else:
        assert len(results) == 1
        assert text[results[0].start : results[0].end] == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("គណនីលេខ 0012-3456-7890-1234", "0012-3456-7890-1234"),
        ("គណនីលេខ 0012.3456.7890.1234", "0012.3456.7890.1234"),
        ("គណនីលេខ 0012/3456/7890/1234", "0012/3456/7890/1234"),
    ],
)
def test_bank_account_four_group_16_digit_span_not_split(text, expected):
    results = KhmerBankAccountRecognizer().analyze(text, [])
    assert len(results) == 1
    assert text[results[0].start : results[0].end] == expected


def test_bank_account_mixed_group_counts_prefer_balanced_boundaries():
    cases = [
        (
            "គណនីលេខ 0012 3456 7890 0012 3456",
            ["0012 3456 7890", "0012 3456"],
        ),
        (
            "គណនីលេខ 0012 3456 0012 3456",
            ["0012 3456", "0012 3456"],
        ),
        (
            "គណនីលេខ 0012 3456 0012 3456 7890",
            ["0012 3456", "0012 3456 7890"],
        ),
    ]
    for text, expected in cases:
        results = KhmerBankAccountRecognizer().analyze(text, [])
        assert [text[result.start : result.end] for result in results] == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("គណនីលេខ 001 234 56", "001 234 56"),
        ("គណនីលេខ 001 2345 6", "001 2345 6"),
        ("គណនីលេខ (001)234 56", "(001)234 56"),
    ],
)
def test_bank_account_short_grouped_chunks(text, expected):
    results = KhmerBankAccountRecognizer().analyze(text, [])
    assert len(results) == 1
    assert text[results[0].start : results[0].end] == expected


def test_bank_account_thousand_grouped_accounts_stay_three_group_balanced():
    text = "0012 3456 7890 " * 1000
    recognizer = KhmerBankAccountRecognizer(requires_context=False)
    results = recognizer.analyze(text, [])
    assert len(results) == 1000
    assert all(text[result.start : result.end] == "0012 3456 7890" for result in results)


def test_bank_account_phone_context_penalizes_grouped_phone_like_run():
    text = "ទូរសព្ទ 012 345 678 និងគណនី"
    results = KhmerBankAccountRecognizer().analyze(text, [])
    assert len(results) == 1
    assert results[0].recognition_metadata["conflict_hit"] is True
