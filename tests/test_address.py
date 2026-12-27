import pytest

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


def test_address_long_unit_is_covered_to_safe_boundary():
    text = "ភូមិ" + "ក" * 500
    results = KhmerAddressRecognizer(max_unit_chars=40).analyze(text, [])
    assert len(results) == 1
    assert text[results[0].start : results[0].end] == text


def test_address_long_unit_tail_is_not_left_exposed():
    text = "ភូមិ" + "ក" * 70 + " បន្ទប់ 12"
    results = KhmerAddressRecognizer().analyze(text, [])
    assert len(results) == 1
    span = text[results[0].start : results[0].end]
    assert span == text
    assert "ក" * 70 in span


def test_address_more_than_twenty_units_scans_full_document():
    text = "ភូមិដឹងកុក," * 25 + " ខេត្តសៀមរាប ភូមិដឹងកុក"
    results = KhmerAddressRecognizer().analyze(text, [])
    assert len(results) == 26
    assert text[results[-1].start : results[-1].end] == "ខេត្តសៀមរាប ភូមិដឹងកុក"


def test_address_unsegmented_prose_is_conservatively_over_captured():
    text = "ខេត្តសៀមរាបមានអាកាសធាតុល្អ"
    results = KhmerAddressRecognizer().analyze(text, [])
    assert len(results) == 1
    assert text[results[0].start : results[0].end] == text


def test_address_does_not_match_admin_keyword_inside_compound_word():
    assert KhmerAddressRecognizer().analyze("ភូមិសាស្ត្រខ្មែរ", []) == []


def test_address_does_not_match_khan_inside_lakkhakhan():
    text = "ត្រូវបំពេញកាតព្វកិច្ចតាមលក្ខខណ្ឌដែលបានព្រមព្រៀង។"
    assert KhmerAddressRecognizer().analyze(text, []) == []
    from khmer_pii import redact

    assert redact(text).text == text


def test_address_stops_before_trailing_year_and_currency():
    recognizer = KhmerAddressRecognizer()
    for text, expected in [
        ("ខេត្តសៀមរាប 2024", "ខេត្តសៀមរាប"),
        ("ខេត្តសៀមរាប 100 ដុល្លារ", "ខេត្តសៀមរាប"),
    ]:
        results = recognizer.analyze(text, [])
        assert len(results) == 1
        assert text[results[0].start : results[0].end] == expected


def test_address_stop_word_does_not_match_prefix_of_longer_word():
    text = "ខេត្តសៀមរាប ជាយក្រុង"
    results = KhmerAddressRecognizer().analyze(text, [])
    assert len(results) == 1
    assert text[results[0].start : results[0].end] == text


@pytest.mark.parametrize(
    "text",
    [
        "ខេត្តបន្ទាយមានជ័យ",
        "ខេត្តកមានជ័យ",
        "ខេត្តឧត្តរមានជ័យ",
        "ខេត្តកបានជ័យ",
        "ខេត្តកមិនជ័យ",
        "ខេត្តកទៅជ័យ",
        "ខេត្តកមកជ័យ",
        "ខេត្តករស់ជ័យ",
        "ខេត្តកអាចជ័យ",
        "ខេត្តកត្រូវជ័យ",
        "ខេត្តកនឹងជ័យ",
        "ខេត្តកនិងជ័យ",
        "ខេត្តកឬជ័យ",
        "ខេត្តកដែលជ័យ",
        "ខេត្តកគឺជ័យ",
        "ខេត្តកហើយជ័យ",
        "ខេត្តកនៅជ័យ",
        "ខេត្តបានលុង",
        "ក្រុងបានលុង",
    ],
)
def test_address_stop_word_does_not_truncate_place_names(text):
    from khmer_pii import redact

    results = KhmerAddressRecognizer().analyze(text, [])
    assert len(results) == 1
    assert text[results[0].start : results[0].end] == text
    assert redact(text).text == "<ADDRESS>"


@pytest.mark.parametrize(
    "text",
    [
        "អនុសង្កាត់ដឹងកុក",
        "អនុភូមិដឹងកុក",
        "ឧបសង្កាត់ដឹងកុក",
        "ប្រភូមិដឹងកុក",
        "មហាសង្កាត់ដឹងកុក",
    ],
)
def test_address_ignores_keyword_inside_prefixed_compound(text):
    assert KhmerAddressRecognizer().analyze(text, []) == []


def test_address_keeps_house_number_and_stops_before_currency_or_phone_label():
    recognizer = KhmerAddressRecognizer()
    cases = [
        ("ខេត្តសៀមរាប ផ្ទះលេខ 2024", "ខេត្តសៀមរាប ផ្ទះលេខ 2024"),
        ("ខេត្តសៀមរាប 100000 ដុល្លារ", "ខេត្តសៀមរាប"),
        ("ខេត្តសៀមរាប $100", "ខេត្តសៀមរាប"),
        ("ខេត្តសៀមរាប telephone 012345678", "ខេត្តសៀមរាប"),
    ]
    for text, expected in cases:
        results = recognizer.analyze(text, [])
        assert len(results) == 1
        assert text[results[0].start : results[0].end] == expected


def test_address_scanning_scales_for_many_units():
    import time

    text = "ភូមិដឹងកុក, " * 1000
    started = time.perf_counter()
    results = KhmerAddressRecognizer().analyze(text, [])
    elapsed = time.perf_counter() - started
    assert len(results) == 1000
    assert elapsed < 2.0


def test_address_stops_before_phone_and_person():
    text = "ខេត្តភ្នំពេញ ផ្ទះលេខ ១២ ទូរសព្ទ 012 345 678 សុខ ដារា"
    results = KhmerAddressRecognizer().analyze(text, [])
    assert len(results) == 1
    value = text[results[0].start : results[0].end]
    assert value == "ខេត្តភ្នំពេញ ផ្ទះលេខ ១២"
    assert "012 345 678" not in value
    assert "សុខ ដារា" not in value


def test_address_stops_before_passport_email_and_name():
    recognizer = KhmerAddressRecognizer()
    cases = [
        ("ខេត្តសៀមរាប លិខិតឆ្លងដែន K1234567", "ខេត្តសៀមរាប"),
        ("ខេត្តសៀមរាប dara.sok@example.com", "ខេត្តសៀមរាប"),
        ("ខេត្តសៀមរាប សុខ ដារា", "ខេត្តសៀមរាប"),
        ("ខេត្តសៀមរាប 012 345 678", "ខេត្តសៀមរាប"),
    ]
    for text, expected in cases:
        results = recognizer.analyze(text, [])
        assert len(results) == 1
        assert text[results[0].start : results[0].end] == expected


def test_address_does_not_absorb_unrelated_prose():
    text = "ខេត្តសៀមរាប មានអាកាសធាតុល្អ"
    results = KhmerAddressRecognizer().analyze(text, [])
    assert len(results) == 1
    assert text[results[0].start : results[0].end] == "ខេត្តសៀមរាប"
