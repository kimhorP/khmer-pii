from __future__ import annotations

from datetime import date

import pytest

from khmer_pii import analyze, build_analyzer, get_recognizers, redact
from khmer_pii.recognizers.date_of_birth import KhmerDateOfBirthRecognizer

FIXED_TODAY = date(2025, 6, 15)


def _recognizer(**kwargs) -> KhmerDateOfBirthRecognizer:
    kwargs.setdefault("today", FIXED_TODAY)
    return KhmerDateOfBirthRecognizer(**kwargs)


def _matches(text: str, recognizer: KhmerDateOfBirthRecognizer | None = None) -> list:
    return (recognizer or _recognizer()).analyze(text, [])


@pytest.mark.parametrize(
    ("raw", "iso"),
    [
        ("12/03/1990", "1990-03-12"),
        ("12-03-1990", "1990-03-12"),
        ("12.03.1990", "1990-03-12"),
        ("12 03 1990", "1990-03-12"),
        ("1990-03-12", "1990-03-12"),
        ("1990/03/12", "1990-03-12"),
        ("1990.03.12", "1990-03-12"),
        ("1990 03 12", "1990-03-12"),
    ],
)
def test_labeled_numeric_date_formats_are_detected(raw, iso):
    text = f"DOB {raw}"
    results = _matches(text)
    assert len(results) == 1
    result = results[0]
    assert result.entity_type == "DATE_OF_BIRTH"
    assert text[result.start : result.end] == raw
    assert result.recognition_metadata["normalized_value"] == iso


@pytest.mark.parametrize(
    ("label", "raw", "iso"),
    [
        ("ថ្ងៃខែឆ្នាំកំណើត៖", "០១/០២/១៩៩០", "1990-02-01"),
        ("ថ្ងៃកំណើត", "១២-០៣-១៩៩៥", "1995-03-12"),
        ("ថ្ងៃខែកំណើត", "២៩/០២/២០០០", "2000-02-29"),
    ],
)
def test_khmer_labels_and_khmer_digits_are_detected(label, raw, iso):
    text = f"{label} {raw}"
    results = _matches(text)
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == raw
    assert result.recognition_metadata["normalized_value"] == iso
    assert result.recognition_metadata["matched_text"] == raw


@pytest.mark.parametrize(
    "label",
    ["DOB", "D.O.B.", "date of birth", "birth date", "birthdate", "born"],
)
def test_english_labels_are_detected(label):
    result = _matches(f"{label} 12/03/1990")
    assert len(result) == 1
    assert result[0].recognition_metadata["normalized_value"] == "1990-03-12"


@pytest.mark.parametrize("label", ["dob", "Date of Birth", "BIRTHDATE"])
def test_latin_labels_are_case_insensitive(label):
    results = _matches(f"{label}: 12/03/1990")
    assert len(results) == 1
    assert results[0].recognition_metadata["normalized_value"] == "1990-03-12"


@pytest.mark.parametrize(
    "text",
    [
        "adobo 01/02/1990",
        "reborn 01/02/1990",
        "dobson 01/02/1990",
        "birthdates 01/02/1990",
        "date of birthdates 01/02/1990",
    ],
)
def test_latin_dob_labels_require_ascii_word_boundaries(text):
    assert _matches(text) == []


def test_latin_dob_label_with_punctuation_boundaries_is_detected():
    for text in ("DOB: 12/03/1990", "(born 12/03/1990)"):
        results = _matches(text)
        assert len(results) == 1
        assert text[results[0].start : results[0].end] == "12/03/1990"


def test_label_before_and_after_date_are_detected():
    before = "DOB: 12/03/1990"
    after = "12/03/1990 DOB"
    khmer_after = "12/03/1990 ថ្ងៃកំណើត"
    for text in (before, after, khmer_after):
        results = _matches(text)
        assert len(results) == 1
        assert text[results[0].start : results[0].end] == "12/03/1990"


@pytest.mark.parametrize(
    "text",
    [
        "12/03/1990",
        "ឆ្នាំ 1990-03-12",
        "The meeting is on 12.03.1990.",
        "កាលបរិច្ឆេទ ០១/០២/១៩៩០",
    ],
)
def test_bare_dates_without_dob_label_return_no_result(text):
    assert _matches(text) == []


def test_label_outside_context_window_returns_no_result():
    assert _matches("DOB" + " " * 40 + "12/03/1990") == []
    assert _matches("12/03/1990" + " " * 11 + "DOB") == []


def test_label_at_context_window_boundary_is_detected():
    left = "DOB" + " " * 37 + "12/03/1990"
    right = "12/03/1990" + " " * 7 + "DOB"
    assert len(_matches(left)) == 1
    assert len(_matches(right)) == 1


def test_conflicting_khmer_label_rejects_issue_date_and_keeps_dob():
    text = "ថ្ងៃចេញ 01/02/2020 ថ្ងៃខែឆ្នាំកំណើត 01/02/1990"
    results = _matches(text)
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == "01/02/1990"
    assert result.recognition_metadata["normalized_value"] == "1990-02-01"
    assert result.recognition_metadata["conflict_hit"] is False


def test_closer_conflict_label_between_dob_label_and_date_rejects():
    assert _matches("DOB issue date 01/02/2020") == []
    assert _matches("DOB expiry 01/02/2020") == []
    assert _matches("ប៉ុន្តែ DOB ថ្ងៃចេញ 01/02/2020") == []


def test_conflict_label_farther_than_dob_label_allows_match():
    text = "issue date 01/01/2020 DOB 01/02/1990"
    results = _matches(text)
    assert [
        (text[r.start : r.end], r.recognition_metadata["normalized_value"]) for r in results
    ] == [("01/02/1990", "1990-02-01")]


def test_dob_label_does_not_gate_bare_date_on_next_line():
    text = "DOB: 05/03/1990\n12/03/1991"
    results = _matches(text)
    assert [
        (text[r.start : r.end], r.recognition_metadata["normalized_value"]) for r in results
    ] == [("05/03/1990", "1990-03-05")]


def test_same_line_conflict_label_not_overridden_by_previous_line_dob():
    text = "DOB / issue date: 01/02/2020\nDOB: 31/02/1990"
    assert _matches(text) == []


def test_previous_line_dob_label_does_not_gate_next_line_khmer_date():
    text = "DOB: 01/01/2999\nកាលបរិច្ឆេទ ១២/០៣/១៩៩០"
    assert _matches(text) == []


def test_context_windows_stop_at_crlf_line_breaks():
    text = "DOB: 05/03/1990\r\n12/03/1991\r\nDOB: 06/03/1991"
    results = _matches(text)
    assert [
        (text[r.start : r.end], r.recognition_metadata["normalized_value"]) for r in results
    ] == [
        ("05/03/1990", "1990-03-05"),
        ("06/03/1991", "1991-03-06"),
    ]


@pytest.mark.parametrize(
    "raw",
    [
        "31/02/2020",
        "02/30/1990",
        "31/04/1990",
        "29/02/1900",
        "29/02/2001",
        "12/13/1990",
        "00/01/1990",
        "01/00/1990",
    ],
)
def test_invalid_calendar_dates_are_rejected(raw):
    assert _matches(f"DOB {raw}") == []


def test_leap_day_is_validated():
    accepted = _matches("DOB 29/02/2000")
    assert len(accepted) == 1
    assert accepted[0].recognition_metadata["normalized_value"] == "2000-02-29"


def test_future_dates_are_rejected_with_fixed_today():
    assert _matches("DOB 16/06/2025") == []
    assert _matches("DOB 01/01/2026") == []
    assert len(_matches("DOB 15/06/2025")) == 1


def test_callable_today_is_resolved_on_each_analyze_call():
    days = iter([date(2024, 1, 1), date(2026, 1, 1)])
    recognizer = KhmerDateOfBirthRecognizer(today=lambda: next(days))
    assert recognizer.analyze("DOB 01/01/2025", []) == []
    assert len(recognizer.analyze("DOB 01/01/2025", [])) == 1


def test_years_before_1900_are_rejected_and_1900_is_accepted():
    assert _matches("DOB 12/03/1899") == []
    accepted = _matches("DOB 12/03/1900")
    assert len(accepted) == 1
    assert accepted[0].recognition_metadata["normalized_value"] == "1900-03-12"


@pytest.mark.parametrize(
    "text",
    [
        "DOB 012/03/1990",
        "DOB 12/03/19901",
        "DOB abc12/03/1990",
        "DOB 12/03-1990",
    ],
)
def test_numeric_boundary_violations_are_rejected(text):
    assert _matches(text) == []


def test_punctuation_adjacent_to_valid_date_is_allowed():
    text = "DOB (12/03/1990)."
    results = _matches(text)
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == "12/03/1990"
    assert result.recognition_metadata["normalized_value"] == "1990-03-12"


def test_result_metadata_and_explanation():
    text = "ថ្ងៃខែឆ្នាំកំណើត៖ ០១/០២/១៩៩០"
    result = _matches(text)[0]
    metadata = result.recognition_metadata
    assert result.entity_type == "DATE_OF_BIRTH"
    assert result.score == 0.75
    assert metadata["recognizer_name"] == "KhmerDateOfBirthRecognizer"
    assert metadata["matched_text"] == "០១/០២/១៩៩០"
    assert metadata["normalized_value"] == "1990-02-01"
    assert metadata["context_hit"] is True
    assert metadata["conflict_hit"] is False
    assert metadata["language"] == "km"
    assert result.analysis_explanation is not None
    assert result.analysis_explanation.recognizer == "KhmerDateOfBirthRecognizer"


def test_date_of_birth_in_both_profiles():
    for profile, language in (("khmer", "km"), ("english", "en")):
        recognizers = [
            recognizer
            for recognizer in get_recognizers(profile)
            if isinstance(recognizer, KhmerDateOfBirthRecognizer)
        ]
        assert len(recognizers) == 1
        assert recognizers[0].supported_language == language

        text = "DOB: 12/03/1990"
        analyzer = build_analyzer(profile)
        results = analyzer.analyze(text=text, language=language)
        dob = [result for result in results if result.entity_type == "DATE_OF_BIRTH"]
        assert len(dob) == 1
        assert text[dob[0].start : dob[0].end] == "12/03/1990"
        assert dob[0].recognition_metadata["language"] == language


def test_date_of_birth_through_profile_analyze_and_khmer_digits():
    text = "ថ្ងៃខែឆ្នាំកំណើត៖ ០១/០២/១៩៩០"
    results = analyze(text)
    assert [(result.entity_type, text[result.start : result.end]) for result in results] == [
        ("DATE_OF_BIRTH", "០១/០២/១៩៩០")
    ]


def test_default_redaction_and_entities_filter():
    text = "ថ្ងៃខែឆ្នាំកំណើត៖ ០១/០២/១៩៩០ ទូរសព្ទ 012 345 678"
    assert redact(text).text == ("ថ្ងៃខែឆ្នាំកំណើត៖ <DATE_OF_BIRTH> ទូរសព្ទ <PHONE_NUMBER>")
    filtered = analyze(text, entities=["DATE_OF_BIRTH"])
    assert [
        (result.entity_type, result.recognition_metadata["normalized_value"]) for result in filtered
    ] == [("DATE_OF_BIRTH", "1990-02-01")]
    assert redact(text, entities=["DATE_OF_BIRTH"]).text == (
        "ថ្ងៃខែឆ្នាំកំណើត៖ <DATE_OF_BIRTH> ទូរសព្ទ 012 345 678"
    )
