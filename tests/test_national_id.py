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
