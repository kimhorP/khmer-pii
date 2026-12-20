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


def test_person_stoplist_and_unknown_names():
    assert KhmerPersonRecognizer().analyze("លោក កែវ សុខា", []) == []
    assert KhmerPersonRecognizer().analyze("លោក ហង្ស សុខារិទ្ធ", []) == []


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
