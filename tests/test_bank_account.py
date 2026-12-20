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
