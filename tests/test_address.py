from khmer_pii.recognizers.address import KhmerAddressRecognizer


def test_address_multi_unit_merges_on_spaces():
    text = "អាសយដ្ឋាន ភូមិដឹងកុក សង្កាត់វត្តភ្នំ ខណ្ឌដូនពេញ"
    results = KhmerAddressRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert result.entity_type == "ADDRESS"
    assert text[result.start : result.end] == "ភូមិដឹងកុក សង្កាត់វត្តភ្នំ ខណ្ឌដូនពេញ"
    assert result.score == 0.80
    assert result.recognition_metadata["unit_count"] == 3
    assert result.recognition_metadata["units"] == ["village", "sangkat", "khan"]
    assert result.recognition_metadata["context_hit"] is True


def test_address_label_is_not_included_in_span():
    text = "អាសយដ្ឋាន៖ ខេត្តសៀមរាប"
    results = KhmerAddressRecognizer().analyze(text, [])
    assert len(results) == 1
    assert text[results[0].start : results[0].end] == "ខេត្តសៀមរាប"
    assert results[0].start == len("អាសយដ្ឋាន៖ ")


def test_address_single_unit_low_score():
    results = KhmerAddressRecognizer().analyze("ខេត្តសៀមរាប", [])
    assert len(results) == 1
    assert results[0].score == 0.50
    assert results[0].recognition_metadata["context_hit"] is False


def test_address_comma_stops_merging():
    text = "ភូមិដឹងកុក, សង្កាត់វត្តភ្នំ, ខណ្ឌដូនពេញ"
    results = KhmerAddressRecognizer().analyze(text, [])
    assert len(results) == 3
    values = [text[result.start : result.end] for result in results]
    assert values == ["ភូមិដឹងកុក", "សង្កាត់វត្តភ្នំ", "ខណ្ឌដូនពេញ"]
    assert all(result.score == 0.50 for result in results)


def test_address_inline_and_stop_word():
    results = KhmerAddressRecognizer().analyze("គាត់រស់នៅភូមិដឹងកុក។", [])
    assert len(results) == 1
    text = "គាត់រស់នៅភូមិដឹងកុក។"
    assert text[results[0].start : results[0].end] == "ភូមិដឹងកុក"

    text2 = "ភូមិដឹងកុក ហើយធ្វើការនៅសាលា"
    results2 = KhmerAddressRecognizer().analyze(text2, [])
    assert len(results2) == 1
    assert text2[results2[0].start : results2[0].end] == "ភូមិដឹងកុក"


def test_address_ignores_keyword_without_unit_name():
    assert KhmerAddressRecognizer().analyze("ភូមិ។", []) == []
    assert KhmerAddressRecognizer().analyze("គាត់នៅរាជធានី។", []) == []


def test_address_khmer_digits_in_street_prefix():
    text = "ផ្លូវលេខ ២៧១ ភូមិដឹងកុក"
    results = KhmerAddressRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == "ផ្លូវលេខ ២៧១ ភូមិដឹងកុក"
    assert result.score == 0.80
    assert result.recognition_metadata["unit_count"] == 2


def test_address_long_unit_is_bounded():
    text = "ភូមិ" + "ក" * 500
    results = KhmerAddressRecognizer(max_unit_chars=40).analyze(text, [])
    assert len(results) == 1
    assert results[0].end - results[0].start <= len("ភូមិ") + 40
