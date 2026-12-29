import sys
from pathlib import Path

import pytest

from khmer_pii import EngineResult, OperatorConfig, RecognizerResult, redact
from khmer_pii.redact import build_operators, redact_analyzed, redact_results

TEXT = "លោក សុខ ដារា ទូរសព្ទ 012 345 678"
FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


def test_redact_default_placeholder():
    result = redact(TEXT)
    assert isinstance(result, EngineResult)
    assert result.text == "លោក <PERSON> ទូរសព្ទ <PHONE_NUMBER>"

    by_type = {item.entity_type: item for item in result.items}
    assert set(by_type) == {"PERSON", "PHONE_NUMBER"}
    assert by_type["PERSON"].operator == "replace"
    assert by_type["PERSON"].text == "<PERSON>"
    assert by_type["PHONE_NUMBER"].text == "<PHONE_NUMBER>"


def test_redact_custom_operator_map():
    result = redact(
        TEXT,
        operators={
            "PERSON": OperatorConfig("redact"),
            "DEFAULT": OperatorConfig("replace", {"new_value": "[PII]"}),
        },
    )
    assert result.text == "លោក  ទូរសព្ទ [PII]"


def test_redact_custom_placeholder_through_helper():
    result = redact(TEXT, operators=build_operators("placeholder", "[PII]"))
    assert result.text == "លោក [PII] ទូរសព្ទ [PII]"


def test_redact_mask_style_preserves_length():
    result = redact(TEXT, operators=build_operators("mask"))
    assert result.text == "លោក ******** ទូរសព្ទ ***********"
    assert len(result.text) == len(TEXT)


def test_redact_remove_style():
    result = redact(TEXT, operators=build_operators("redact"))
    assert result.text == "លោក  ទូរសព្ទ "


def test_redact_mask_covers_span_longer_than_anonymizer_example_limit():
    text = "a" * 100_005 + "@example.com"
    result = redact(text, operators=build_operators("mask"))
    assert result.text == "*" * len(text)
    assert len(result.items) == 1
    assert (result.items[0].start, result.items[0].end) == (0, len(text))


def test_redact_results_does_not_merge_adjacent_same_type_spans():
    text = "a " * 1000
    results = [RecognizerResult("THING", index * 2, index * 2 + 1, 0.8) for index in range(1000)]
    result = redact_results(text, results, build_operators("placeholder"))
    assert result.text.count("<THING>") == 1000
    assert result.text == "<THING> " * 1000

    default_result = redact_results(
        "a a", [RecognizerResult("THING", 0, 1, 0.8), RecognizerResult("THING", 2, 3, 0.8)]
    )
    assert default_result.text == "<THING> <THING>"


@pytest.mark.parametrize(
    "text",
    ["020 212 555 5555", "012-345-678-90", "012 345 678 90", "Tel0123456789"],
)
def test_redact_leaves_rejected_overlong_or_embedded_phone_text_unchanged(text):
    assert redact(text).text == text


def test_redact_results_merges_overlapping_same_type_synthetic_spans():
    text = "abcdefghij"
    results = [
        RecognizerResult("PHONE_NUMBER", 0, 6, 0.5),
        RecognizerResult("PHONE_NUMBER", 4, 10, 0.8),
    ]
    result = redact_results(text, results)
    assert result.text == "<PHONE_NUMBER>"
    assert len(result.items) == 1


def test_redact_contract_names_ids_and_terms():
    text = (
        "**ភាគីទី១៖ លោក សុខ ដារ៉ា (Sok Dara)**\n"
        "- អត្តសញ្ញាណប័ណ្ណលេខ៖ ០១០៩៥០០០១២៣៤\n"
        "**ភាគីទី២៖ លោក ចាន់ វិសាល (Chan Visal)**\n"
        "ត្រូវបំពេញកាតព្វកិច្ចតាមលក្ខខណ្ឌដែលបានព្រមព្រៀង។\n"
        "ឈ្មោះ៖ លោក លី វុទ្ធី"
    )
    result = redact(text).text
    assert "លក្ខខណ្ឌ" in result
    for leaked in (
        "សុខ ដារ៉ា",
        "Sok Dara",
        "០១០៩៥០០០១២៣៤",
        "ចាន់ វិសាល",
        "Chan Visal",
        "លី វុទ្ធី",
    ):
        assert leaked not in result


def test_redact_mixed_operators_exact_span_tie_applies_stricter_operator():
    text = "អត្តសញ្ញាណ និងគណនី 123456789"
    result = redact(
        text,
        operators={
            "KH_NATIONAL_ID": OperatorConfig("redact"),
            "DEFAULT": OperatorConfig("keep"),
        },
    )
    assert "123456789" not in result.text
    assert result.text == "អត្តសញ្ញាណ និងគណនី "


def test_redact_mixed_operators_exact_span_tie_from_other_winner():
    text = "អត្តសញ្ញាណ និងគណនី 123456789"
    result = redact(
        text,
        operators={
            "KH_BANK_ACCOUNT": OperatorConfig("redact"),
            "DEFAULT": OperatorConfig("keep"),
        },
    )
    assert "123456789" not in result.text


def test_redact_mixed_operators_containment_does_not_leave_phone_or_name():
    text = "ខេត្តភ្នំពេញ ផ្ទះលេខ ១២ ទូរសព្ទ 012 345 678 សុខ ដារា"
    result = redact(
        text,
        operators={
            "PHONE_NUMBER": OperatorConfig("redact"),
            "PERSON": OperatorConfig("redact"),
            "DEFAULT": OperatorConfig("keep"),
        },
    )
    assert "012 345 678" not in result.text
    assert "សុខ ដារា" not in result.text


def test_redact_results_keep_containing_redact_span_fails_closed():
    text = "xxxxxxxxxx 012345678"
    results = [
        RecognizerResult("ADDRESS", 0, len(text), 0.5),
        RecognizerResult("PHONE_NUMBER", 11, len(text), 0.9),
    ]
    result = redact_results(
        text,
        results,
        {
            "PHONE_NUMBER": OperatorConfig("redact"),
            "DEFAULT": OperatorConfig("keep"),
        },
    )
    assert "012345678" not in result.text


def test_redact_mixed_non_keep_operators_same_rank_raise_clear_error():
    text = "abcdef 0123456789"
    results = [
        RecognizerResult("ADDRESS", 0, len(text), 0.5),
        RecognizerResult("PHONE_NUMBER", 7, len(text), 0.9),
    ]
    with pytest.raises(ValueError, match="Ambiguous mixed operators"):
        redact_results(
            text,
            results,
            {
                "ADDRESS": OperatorConfig("replace", {"new_value": "[A]"}),
                "PHONE_NUMBER": OperatorConfig("replace", {"new_value": "[P]"}),
                "DEFAULT": OperatorConfig("keep"),
            },
        )


def test_redact_rejects_invalid_competing_type_metadata():
    text = "abcdef"
    result = RecognizerResult(
        "PERSON",
        0,
        len(text),
        0.9,
        recognition_metadata={"competing_types": ["bad-type"]},
    )
    with pytest.raises(ValueError, match="Invalid competing type"):
        redact_results(text, [result])


@pytest.mark.parametrize("competing_types", ["PERSON", [123], [None]])
def test_redact_rejects_malformed_competing_types_metadata(competing_types):
    text = "abcdef"
    result = RecognizerResult(
        "PERSON",
        0,
        len(text),
        0.9,
        recognition_metadata={"competing_types": competing_types},
    )
    with pytest.raises(ValueError, match="competing"):
        redact_results(text, [result])


def test_redact_accepts_absent_or_none_competing_types():
    text = "abcdef"
    for metadata in ({}, {"competing_types": None}, {"competing_types": ["PHONE_NUMBER"]}):
        result = RecognizerResult("PERSON", 0, len(text), 0.9, recognition_metadata=metadata)
        assert redact_results(text, [result]).text == "<PERSON>"


def test_redact_union_merge_preserves_competing_type_for_mixed_operators():
    text = "012345678901234"
    results = [
        RecognizerResult(
            "PHONE_NUMBER",
            0,
            9,
            0.5,
            recognition_metadata={"competing_types": ["KH_NATIONAL_ID"]},
        ),
        RecognizerResult("PHONE_NUMBER", 5, 15, 0.9),
    ]
    result = redact_results(
        text,
        results,
        {
            "PHONE_NUMBER": OperatorConfig("keep"),
            "KH_NATIONAL_ID": OperatorConfig("redact"),
            "DEFAULT": OperatorConfig("keep"),
        },
    )
    assert result.text == ""


@pytest.mark.parametrize("chars_to_mask", [0, 1])
def test_partial_mask_does_not_outrank_full_replace_on_overlap(chars_to_mask):
    text = "abcdefghij"
    results = [
        RecognizerResult("ADDRESS", 0, len(text), 0.5),
        RecognizerResult("PHONE_NUMBER", 0, len(text), 0.9),
    ]
    result = redact_results(
        text,
        results,
        {
            "ADDRESS": OperatorConfig("replace", {"new_value": "[PII]"}),
            "PHONE_NUMBER": OperatorConfig(
                "mask",
                {
                    "masking_char": "*",
                    "chars_to_mask": chars_to_mask,
                    "from_end": False,
                },
            ),
            "DEFAULT": OperatorConfig("keep"),
        },
    )
    assert result.text == "[PII]"


def test_partial_mask_selected_for_overlap_is_upgraded_to_full_mask():
    text = "abcdefghij"
    results = [
        RecognizerResult("ADDRESS", 0, len(text), 0.5),
        RecognizerResult("PHONE_NUMBER", 0, len(text), 0.9),
    ]
    result = redact_results(
        text,
        results,
        {
            "ADDRESS": OperatorConfig("keep"),
            "PHONE_NUMBER": OperatorConfig(
                "mask",
                {"masking_char": "*", "chars_to_mask": 1, "from_end": False},
            ),
        },
    )
    assert result.text == "*" * len(text)


def test_custom_operator_overlap_raises_instead_of_leaking():
    text = "abcdefghij"
    results = [
        RecognizerResult("ADDRESS", 0, len(text), 0.5),
        RecognizerResult("PHONE_NUMBER", 0, len(text), 0.9),
    ]
    with pytest.raises(ValueError, match="custom operator"):
        redact_results(
            text,
            results,
            {
                "ADDRESS": OperatorConfig("custom"),
                "DEFAULT": OperatorConfig("keep"),
            },
        )


def test_redact_entity_filter():
    result = redact(TEXT, entities=["PHONE_NUMBER"])
    assert result.text == "លោក សុខ ដារា ទូរសព្ទ <PHONE_NUMBER>"
    assert [item.entity_type for item in result.items] == ["PHONE_NUMBER"]


def test_redact_english_profile():
    result = redact("Passport: P1234567", profile="english")
    assert result.text == "Passport: <KH_PASSPORT>"


def test_redact_bilingual_profile():
    text = "លោក សុខ ដារា និង Dara Sok"
    result = redact(text, profile="bilingual")
    assert result.text == "លោក <PERSON> និង Dara Sok"


def test_redact_empty_and_whitespace_text():
    empty = redact("")
    assert isinstance(empty, EngineResult)
    assert empty.text == ""
    assert empty.items == []

    blank = "   \n\t "
    preserved = redact(blank)
    assert preserved.text == blank
    assert preserved.items == []


def test_redact_non_string_raises_type_error():
    with pytest.raises(TypeError):
        redact(123)


def test_redact_unknown_profile_raises():
    with pytest.raises(ValueError, match="khmer"):
        redact(TEXT, profile="french")


def test_redact_leaves_non_pii_khmer_text_byte_for_byte():
    text = (FIXTURES_DIR / "negative" / "04_khmer_prose.txt").read_text(encoding="utf-8")
    result = redact(text)
    assert result.items == []
    assert result.text == text
    assert result.text.encode("utf-8") == text.encode("utf-8")


def test_redact_non_pii_text_with_joiners_and_newlines_is_unchanged():
    text = "សួស្តី\u200bពិភពលោក\n\nថ្ងៃនេះអាកាសធាតុល្អ។  \n"
    result = redact(text)
    assert result.items == []
    assert result.text.encode("utf-8") == text.encode("utf-8")


def test_redact_preserves_offsets_with_khmer_digits():
    text = "ទូរសព្ទ ០១២ ៣៤៥ ៦៧៨!"
    result = redact(text)
    assert result.text == "ទូរសព្ទ <PHONE_NUMBER>!"

    masked = redact(text, operators=build_operators("mask"))
    assert masked.text == "ទូរសព្ទ ***********!"
    assert len(masked.text) == len(text)


def test_redact_preserves_offsets_with_zero_width_spaces():
    text = "ទូរសព្ទ\u200b012 345 678"
    result = redact(text)
    assert result.text == "ទូរសព្ទ\u200b<PHONE_NUMBER>"

    internal = "012\u200b345 678 បានមក"
    result = redact(internal)
    assert result.text == "<PHONE_NUMBER> បានមក"


@pytest.mark.parametrize(
    ("style", "placeholder", "operator_name", "params"),
    [
        ("placeholder", None, "replace", {}),
        ("placeholder", "", "replace", {}),
        ("placeholder", "[PII]", "replace", {"new_value": "[PII]"}),
        ("redact", None, "redact", {}),
        (
            "mask",
            None,
            "mask",
            {"masking_char": "*", "chars_to_mask": sys.maxsize, "from_end": False},
        ),
    ],
)
def test_build_operators_maps_styles(style, placeholder, operator_name, params):
    operators = build_operators(style, placeholder)
    assert list(operators) == ["DEFAULT"]
    config = operators["DEFAULT"]
    assert config.operator_name == operator_name
    assert config.params == params


def test_build_operators_rejects_unknown_style():
    with pytest.raises(ValueError, match="Valid styles are"):
        build_operators("reverse")


def test_redact_conflict_union_clears_stale_span_metadata():
    text = "abcdefghij"
    results = [
        RecognizerResult(
            "ADDRESS",
            0,
            10,
            0.5,
            recognition_metadata={
                "matched_text": "abcdefghij",
                "normalized_value": "x",
                "overlaps": [{"type": "PHONE_NUMBER", "start": 3, "end": 6}],
            },
        ),
        RecognizerResult(
            "PHONE_NUMBER",
            3,
            6,
            0.9,
            recognition_metadata={"matched_text": "def", "normalized_value": "y"},
        ),
    ]
    _, applied = redact_analyzed(
        text,
        results,
        {
            "PHONE_NUMBER": OperatorConfig("redact"),
            "DEFAULT": OperatorConfig("keep"),
        },
    )
    assert len(applied) == 1
    metadata = applied[0].recognition_metadata or {}
    assert "matched_text" not in metadata
    assert "normalized_value" not in metadata
    assert "overlaps" not in metadata


def test_redact_module_does_not_expose_leaky_prepare_results():
    import khmer_pii.redact as redact_module

    assert not hasattr(redact_module, "prepare_results")


def test_redact_partial_mask_from_start():
    text = "abcdef"
    results = [RecognizerResult("THING", 0, len(text), 0.8)]
    result = redact_results(
        text,
        results,
        {
            "DEFAULT": OperatorConfig(
                "mask",
                {"masking_char": "#", "chars_to_mask": 2, "from_end": False},
            )
        },
    )
    assert result.text == "##cdef"
    item = result.items[0]
    assert item.operator == "mask"
    assert item.text == "##cdef"
    assert (item.start, item.end) == (0, len(text))


def test_redact_partial_mask_from_end():
    text = "abcdef"
    results = [RecognizerResult("THING", 0, len(text), 0.8)]
    result = redact_results(
        text,
        results,
        {
            "DEFAULT": OperatorConfig(
                "mask",
                {"masking_char": "*", "chars_to_mask": 2, "from_end": True},
            )
        },
    )
    assert result.text == "abcd**"


def test_redact_mask_zero_chars_leaves_text():
    text = "abcdef"
    results = [RecognizerResult("THING", 0, len(text), 0.8)]
    result = redact_results(
        text,
        results,
        {
            "DEFAULT": OperatorConfig(
                "mask",
                {"masking_char": "*", "chars_to_mask": 0, "from_end": False},
            )
        },
    )
    assert result.text == text
    assert result.items[0].operator == "mask"
    assert result.items[0].text == text


def test_redact_keep_operator_preserves_span():
    text = "abcdef"
    results = [RecognizerResult("THING", 1, 4, 0.8)]
    result = redact_results(text, results, {"DEFAULT": OperatorConfig("keep")})
    assert result.text == text
    item = result.items[0]
    assert item.operator == "keep"
    assert item.text == "bcd"


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"masking_char": "**", "chars_to_mask": 1, "from_end": False},
        {"masking_char": 1, "chars_to_mask": 1, "from_end": False},
        {"masking_char": "*", "chars_to_mask": "1", "from_end": False},
        {"masking_char": "*", "chars_to_mask": True, "from_end": False},
        {"masking_char": "*", "chars_to_mask": 1, "from_end": "no"},
    ],
)
def test_redact_rejects_invalid_mask_params(params):
    with pytest.raises(ValueError, match="mask operator"):
        redact_results(
            "abcdef",
            [RecognizerResult("THING", 0, 6, 0.8)],
            {"DEFAULT": OperatorConfig("mask", params)},
        )


def test_redact_custom_callable_success():
    result = redact_results(
        "abcdef",
        [RecognizerResult("THING", 1, 4, 0.8)],
        {"DEFAULT": OperatorConfig("custom", {"lambda": lambda value: f"[{len(value)}]"})},
    )
    assert result.text == "a[3]ef"
    item = result.items[0]
    assert item.operator == "custom"
    assert item.text == "[3]"


def test_redact_custom_non_string_return_raises():
    with pytest.raises(ValueError, match="return a string"):
        redact_results(
            "abcdef",
            [RecognizerResult("THING", 0, 6, 0.8)],
            {"DEFAULT": OperatorConfig("custom", {"lambda": lambda value: 123})},
        )


def test_redact_custom_missing_callable_raises():
    with pytest.raises(ValueError, match="callable"):
        redact_results(
            "abcdef",
            [RecognizerResult("THING", 0, 6, 0.8)],
            {"DEFAULT": OperatorConfig("custom")},
        )


def test_redact_custom_non_callable_lambda_raises():
    with pytest.raises(ValueError, match="callable"):
        redact_results(
            "abcdef",
            [RecognizerResult("THING", 0, 6, 0.8)],
            {"DEFAULT": OperatorConfig("custom", {"lambda": "not callable"})},
        )


def test_redact_mutated_unknown_operator_raises():
    config = OperatorConfig("replace")
    config.operator_name = "hash"
    with pytest.raises(ValueError, match="Unsupported operator"):
        redact_results("abcdef", [RecognizerResult("THING", 0, 6, 0.8)], {"DEFAULT": config})


def test_redact_default_union_on_partially_overlapping_different_types():
    text = "abcdefghij"
    results = [
        RecognizerResult("ADDRESS", 0, 6, 0.5),
        RecognizerResult("PHONE_NUMBER", 4, 10, 0.9),
    ]
    result = redact_results(text, results)
    assert result.text == "<PHONE_NUMBER>"
    assert len(result.items) == 1
    item = result.items[0]
    assert item.entity_type == "PHONE_NUMBER"
    assert item.operator == "replace"
    assert (item.start, item.end) == (0, len(result.text))


def test_redact_items_use_output_offsets():
    text = "a 012345678 b"
    results = [RecognizerResult("PHONE_NUMBER", 2, 11, 0.8)]
    result = redact_results(text, results)
    assert result.text == "a <PHONE_NUMBER> b"
    item = result.items[0]
    assert item.text == "<PHONE_NUMBER>"
    assert (item.start, item.end) == (2, 2 + len("<PHONE_NUMBER>"))
    assert item.score == 0.8


@pytest.mark.parametrize(
    ("text", "result", "match"),
    [
        ("abcdef", RecognizerResult("PERSON", 4, 2, 0.8), "out of range"),
        ("abcdef", RecognizerResult("PERSON", -1, 2, 0.8), "out of range"),
        ("abcdef", RecognizerResult("PERSON", 0, 7, 0.8), "out of range"),
        ("abcdef", RecognizerResult("PERSON", 2, 2, 0.8), "out of range"),
        ("abcdef", RecognizerResult("PERSON", True, 3, 0.8), "start must be an integer"),
        ("abcdef", RecognizerResult("PERSON", 0, False, 0.8), "end must be an integer"),
        ("abcdef", RecognizerResult("PERSON", 0, "2", 0.8), "end must be an integer"),
        ("a   b", RecognizerResult("PERSON", 1, 4, 0.8), "non-whitespace"),
        ("abcdef", RecognizerResult("", 0, 2, 0.8), "entity_type"),
        ("abcdef", RecognizerResult("PERSON-NUMBER", 0, 2, 0.8), "entity_type"),
        ("abcdef", RecognizerResult("person", 0, 2, 0.8), "entity_type"),
    ],
)
def test_redact_results_rejects_invalid_result_spans(text, result, match):
    with pytest.raises(ValueError, match=match):
        redact_results(text, [result])


def test_redact_analyzed_rejects_invalid_result_spans():
    with pytest.raises(ValueError, match="out of range"):
        redact_analyzed("abcdef", [RecognizerResult("PERSON", 4, 2, 0.8)])


def test_partial_mask_overlap_upgrade_does_not_affect_unrelated_same_type_span():
    text = "AAAA BBBBCCCCCCCCDD"
    results = [
        RecognizerResult("PERSON", 0, 4, 0.8),
        RecognizerResult("PERSON", 5, 15, 0.9),
        RecognizerResult("PHONE_NUMBER", 8, 17, 0.8),
    ]
    result = redact_results(
        text,
        results,
        {
            "DEFAULT": OperatorConfig(
                "mask",
                {"masking_char": "*", "chars_to_mask": 2, "from_end": False},
            )
        },
    )
    assert result.text == "**AA " + "*" * 12 + "DD"
    assert [item.text for item in result.items] == ["**AA", "*" * 12]
