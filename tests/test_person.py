from khmer_pii.recognizers.person import KhmerPersonRecognizer


def test_person_with_honorific():
    text = "លោក សុខ ដារា"
    results = KhmerPersonRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert result.entity_type == "PERSON"
    assert text[result.start : result.end] == "សុខ ដារា"
    assert result.score == 0.70
    assert result.recognition_metadata["context_type"] == "honorific"
    assert result.recognition_metadata["token_count"] == 2


def test_person_with_label_and_punctuation():
    text = "ឈ្មោះ៖ ហង្ស សុខា"
    results = KhmerPersonRecognizer().analyze(text, [])
    assert len(results) == 1
    assert results[0].score == 0.60
    assert results[0].recognition_metadata["context_type"] == "label"
    assert text[results[0].start : results[0].end] == "ហង្ស សុខា"


def test_person_bare():
    text = "សុខ ដារា បានមក។"
    results = KhmerPersonRecognizer().analyze(text, [])
    assert len(results) == 1
    assert results[0].score == 0.40
    assert results[0].recognition_metadata["context_type"] is None


def test_person_three_tokens():
    text = "លោក ម៉េង សុគន្ធ រិទ្ធ"
    results = KhmerPersonRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == "ម៉េង សុគន្ធ រិទ្ធ"
    assert result.recognition_metadata["token_count"] == 3
    assert result.score == 0.70


def test_person_single_token_never_matches():
    assert KhmerPersonRecognizer().analyze("លោក សុខ", []) == []
    assert KhmerPersonRecognizer().analyze("សុខ", []) == []


def test_person_stoplist_names_are_rejected_even_with_honorific():
    assert KhmerPersonRecognizer().analyze("លោក កែវ សុខា", []) == []


def test_person_unknown_given_name_after_honorific_uses_lower_score():
    text = "លោក ចាន់ វិសាល"
    results = KhmerPersonRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == "ចាន់ វិសាល"
    assert result.score == 0.60
    assert result.recognition_metadata["context_type"] == "honorific"
    assert result.recognition_metadata["given_name_known"] is False


def test_person_unknown_given_name_after_label():
    text = "ឈ្មោះ៖ លី វុទ្ធី"
    results = KhmerPersonRecognizer().analyze(text, [])
    assert len(results) == 1
    assert text[results[0].start : results[0].end] == "លី វុទ្ធី"
    assert results[0].score == 0.50
    assert results[0].recognition_metadata["context_type"] == "label"


def test_person_unknown_given_name_without_context_is_rejected():
    assert KhmerPersonRecognizer().analyze("ចាន់ វិសាល បានមក", []) == []
    assert KhmerPersonRecognizer().analyze("ហង្ស សុខារិទ្ធ", []) == []


def test_person_unknown_given_name_rejects_common_non_name_tokens():
    recognizer = KhmerPersonRecognizer()
    assert recognizer.analyze("លោក ចាន់ បានមក", []) == []
    assert recognizer.analyze("លោក ចាន់ និយាយ", []) == []
    assert recognizer.analyze("លោក ចាន់ បាន", []) == []


def test_person_paired_latin_transliteration_is_detected():
    recognizer = KhmerPersonRecognizer()
    text = "លោក សុខ ដារ៉ា (Sok Dara)"
    results = recognizer.analyze(text, [])
    assert [(r.entity_type, text[r.start : r.end]) for r in results] == [
        ("PERSON", "សុខ ដារ៉ា"),
        ("PERSON", "Sok Dara"),
    ]
    assert results[1].score == 0.65
    assert results[1].recognition_metadata["context_type"] == "paired_latin"
    assert results[1].recognition_metadata["context_token"] == "សុខ ដារ៉ា"


def test_person_paired_latin_transliteration_after_unknown_given_name():
    text = "លោក ចាន់ វិសាល (Chan Visal)"
    results = KhmerPersonRecognizer().analyze(text, [])
    assert [text[r.start : r.end] for r in results] == ["ចាន់ វិសាល", "Chan Visal"]


def test_person_paired_latin_ignores_non_name_parenthetical():
    text = "លោក សុខ ដារ៉ា (កម្ពុជា)"
    results = KhmerPersonRecognizer().analyze(text, [])
    assert [text[r.start : r.end] for r in results] == ["សុខ ដារ៉ា"]


def test_person_zero_width_space_preserves_offsets():
    text = "លោក សុខ\u200bដារា"
    results = KhmerPersonRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == "សុខ\u200bដារា"
    assert result.recognition_metadata["normalized_value"] == "សុខ ដារា"
    assert result.score == 0.70


def test_person_context_does_not_cross_sentence_boundary():
    text = "ឈ្មោះ។ ហង្ស សុខា"
    results = KhmerPersonRecognizer().analyze(text, [])
    assert len(results) == 1
    assert results[0].score == 0.40
    assert results[0].recognition_metadata["context_type"] is None


def test_person_does_not_span_newline_or_punctuation():
    text = "ឈ្មោះ៖ ហង្ស សុខា\nសុខ ដារា បានមក។"
    results = KhmerPersonRecognizer().analyze(text, [])
    values = [text[result.start : result.end] for result in results]
    assert values == ["ហង្ស សុខា", "សុខ ដារា"]
    assert results[0].score == 0.60
    assert results[1].score == 0.40


def test_person_does_not_span_newline_or_comma_between_first_pair():
    assert KhmerPersonRecognizer().analyze("លោក ហង្ស\nសុខា", []) == []
    assert KhmerPersonRecognizer().analyze("លោក ហង្ស, សុខា", []) == []


def test_person_detects_unicode_whitespace_between_names():
    for whitespace in ("\u00a0", "\u2003", "\u2009", "\u3000"):
        text = f"លោក សុខ{whitespace}ដារា"
        results = KhmerPersonRecognizer().analyze(text, [])
        assert len(results) == 1
        assert text[results[0].start : results[0].end] == f"សុខ{whitespace}ដារា"
        assert results[0].score == 0.70


def test_person_context_does_not_cross_unicode_line_separators():
    for separator in ("\u2028", "\u2029", "\x0b", "\x0c", "\x85"):
        text = f"ឈ្មោះ{separator}ហង្ស សុខា"
        results = KhmerPersonRecognizer().analyze(text, [])
        assert len(results) == 1
        assert results[0].score == 0.40
        assert results[0].recognition_metadata["context_type"] is None


def test_person_does_not_span_unicode_line_separator():
    text = "លោក ហង្ស\u2028សុខា"
    assert KhmerPersonRecognizer().analyze(text, []) == []


def test_person_adjacent_names_are_not_merged():
    text = "សុខ ដារា ពេជ្រ សុភា"
    results = KhmerPersonRecognizer().analyze(text, [])
    values = [text[result.start : result.end] for result in results]
    assert values == ["សុខ ដារា", "ពេជ្រ សុភា"]
    assert all(result.score == 0.40 for result in results)


def test_person_honorific_that_is_a_given_name_does_not_leak_from_previous_name():
    recognizer = KhmerPersonRecognizer()
    stand_alone = recognizer.analyze("កញ្ញា ចន្ទ សុភា", [])
    assert len(stand_alone) == 1
    assert stand_alone[0].score == 0.70
    assert stand_alone[0].recognition_metadata["context_type"] == "honorific"

    after_name = recognizer.analyze("សុខ កញ្ញា ចន្ទ សុភា", [])
    assert [r.score for r in after_name] == [0.40, 0.40]
    assert after_name[1].recognition_metadata["context_type"] is None


def test_same_line_gap_rejects_empty_gap():
    assert KhmerPersonRecognizer._same_line_gap("abc", 1, 1) is False


def test_person_paired_latin_rejects_job_titles_after_khmer_name():
    recognizer = KhmerPersonRecognizer()
    cases = [
        ("លោកស្រី ចាន់ ដាលីន (HR Officer)", "ចាន់ ដាលីន"),
        ("លោក ស៊ុន វណ្ណៈ (Department Manager)", "ស៊ុន វណ្ណៈ"),
        ("លោក ហេង សុវណ្ណ (HR Director)", "ហេង សុវណ្ណ"),
    ]
    for text, expected in cases:
        results = recognizer.analyze(text, [])
        assert [text[r.start : r.end] for r in results] == [expected]


def test_person_labeled_latin_name_is_detected():
    text = "ឈ្មោះម្ចាស់គណនី៖ SOK VIREAK"
    results = KhmerPersonRecognizer().analyze(text, [])
    assert len(results) == 1
    result = results[0]
    assert text[result.start : result.end] == "SOK VIREAK"
    assert result.score == 0.55
    assert result.recognition_metadata["context_type"] == "label_latin"
    assert result.recognition_metadata["context_token"] == "ឈ្មោះម្ចាស់គណនី"


def test_person_labeled_latin_name_after_english_label():
    for text, expected in [
        ("Customer: Sokha Chan", "Sokha Chan"),
        ("Contact person: Vichea Meng, tel 023 456 789", "Vichea Meng"),
        ("Name: Dara Sok", "Dara Sok"),
    ]:
        results = KhmerPersonRecognizer().analyze(text, [])
        assert [text[r.start : r.end] for r in results] == [expected]


def test_person_reverse_paired_latin_name_matches_khmer_name():
    text = "Contract between Sok Dara (សុខ ដារ៉ា), passport K9876543"
    results = KhmerPersonRecognizer().analyze(text, [])
    values = [text[r.start : r.end] for r in results]
    assert values == ["សុខ ដារ៉ា", "Sok Dara"]
    assert results[1].recognition_metadata["context_type"] == "paired_latin"


def test_person_reverse_paired_rejects_unrelated_latin_phrase():
    text = "Department Manager (សុខ ដារ៉ា)"
    results = KhmerPersonRecognizer().analyze(text, [])
    assert [text[r.start : r.end] for r in results] == ["សុខ ដារ៉ា"]
