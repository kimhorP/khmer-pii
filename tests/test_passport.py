from khmer_pii.recognizers.passport import KhmerPassportRecognizer


def test_passport_with_context():
    text = "លិខិតឆ្លងដែនលេខ K1234567"
    results = KhmerPassportRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert result.entity_type == "KH_PASSPORT"
    assert text[result.start : result.end] == "K1234567"
    assert result.score == 0.80
    assert result.recognition_metadata["context_hit"] is True


def test_passport_without_context():
    results = KhmerPassportRecognizer().analyze("K1234567", [])
    assert len(results) == 1
    assert results[0].score == 0.55
    assert results[0].recognition_metadata["context_hit"] is False


def test_passport_pattern_is_case_insensitive_and_length_strict():
    recognizer = KhmerPassportRecognizer()
    lower = recognizer.analyze("k1234567", [])
    assert len(lower) == 1
    assert lower[0].start == 0
    assert lower[0].end == 8
    assert lower[0].recognition_metadata["normalized_value"] == "k1234567"
    mixed = recognizer.analyze("Passport p1234567", [])
    assert len(mixed) == 1
    assert mixed[0].recognition_metadata["context_hit"] is True
    assert recognizer.analyze("K123456", []) == []
    assert recognizer.analyze("K12345678", []) == []
    assert recognizer.analyze("1K1234567", []) == []
    assert recognizer.analyze("KK1234567", []) == []


def test_passport_pattern_configurable():
    recognizer = KhmerPassportRecognizer(letter_count=2, digit_count=6)
    results = recognizer.analyze("passport KH123456", [])
    assert len(results) == 1
    assert results[0].start == 9
    assert results[0].end == 17
    assert results[0].score == 0.80


def test_passport_khmer_digits_normalized():
    text = "លិខិតឆ្លងដែន K១២៣៤៥៦៧"
    results = KhmerPassportRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == "K១២៣៤៥៦៧"
    assert result.recognition_metadata["normalized_value"] == "K1234567"


def test_passport_eight_digits_with_context():
    text = "លេខលិខិតឆ្លងដែន៖ N12345678"
    results = KhmerPassportRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == "N12345678"
    assert result.score == 0.80
    assert result.recognition_metadata["context_hit"] is True
