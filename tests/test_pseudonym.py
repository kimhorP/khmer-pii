import json
import re
import stat

import pytest

from khmer_pii import (
    EngineResult,
    Pseudonymizer,
    RecognizerResult,
    pseudonymize,
    redact,
    rehydrate,
)
from khmer_pii.redact import redact_results

TEXT = "លោក សុខ ដារា ទូរសព្ទ 012 345 678"
ROUND_TRIP_TEXT = (
    "លោក សុខ ដារា ទូរសព្ទ 012 345 678\n"
    "អ៊ីមែល sok.dara@example.com\n"
    "អត្តសញ្ញាណប័ណ្ណលេខ៖ ០២៣៤៥៦៧៨៩\n"
    "ថ្ងៃខែឆ្នាំកំណើត 05/03/1990"
)
TOKEN_PATTERN = re.compile(r"^<[A-Z_]+_[0-9a-f]{8}>$")


def test_default_redaction_and_pseudonymization_union_the_same_spans():
    text = "xxabcdefghijyy"
    results = [
        RecognizerResult("ADDRESS", 2, 8, 0.5),
        RecognizerResult("PHONE_NUMBER", 6, 12, 0.9),
    ]
    redacted = redact_results(text, results)
    vault = Pseudonymizer()
    pseudonymized = vault.pseudonymize_results(text, results)

    assert redacted.text == "xx<PHONE_NUMBER>yy"
    assert len(redacted.items) == 1
    assert len(pseudonymized.items) == 1
    redacted_item = redacted.items[0]
    pseudo_item = pseudonymized.items[0]
    assert redacted_item.entity_type == pseudo_item.entity_type == "PHONE_NUMBER"
    assert pseudonymized.text == f"xx{pseudo_item.text}yy"
    assert (redacted_item.start, redacted_item.end) == (2, 2 + len("<PHONE_NUMBER>"))
    assert (pseudo_item.start, pseudo_item.end) == (
        len("xx"),
        len("xx") + len(pseudo_item.text),
    )
    assert vault.mapping[pseudo_item.text] == ("PHONE_NUMBER", "abcdefghij")


def test_same_entity_type_and_value_reuses_token_across_calls():
    vault = Pseudonymizer()
    first = vault.pseudonymize(TEXT)
    second = vault.pseudonymize(TEXT)

    assert first.text == second.text
    assert [item.text for item in first.items] == [item.text for item in second.items]
    assert len(vault) == 2
    assert vault._token_for("PERSON", "សុខ ដារា", "") == vault._token_for("PERSON", "សុខ ដារា", "")


def test_same_value_different_entity_type_gets_a_different_token():
    vault = Pseudonymizer()
    person_token = vault._token_for("PERSON", "សុខ ដារា", "")
    other_token = vault._token_for("ORGANIZATION", "សុខ ដារា", "")

    assert person_token != other_token
    assert vault.mapping[person_token] == ("PERSON", "សុខ ដារា")
    assert vault.mapping[other_token] == ("ORGANIZATION", "សុខ ដារា")


@pytest.mark.parametrize(
    "entity_type",
    ["PERSON", "PHONE_NUMBER", "KH_NATIONAL_ID", "DATE_OF_BIRTH", "EMAIL_ADDRESS"],
)
def test_token_format(entity_type):
    vault = Pseudonymizer()
    token = vault._token_for(entity_type, "សុខ ដារា", "")
    assert TOKEN_PATTERN.fullmatch(token)
    assert token.startswith(f"<{entity_type}_")
    assert token.endswith(">")


def test_token_generation_retries_on_existing_token_collision(monkeypatch):
    vault = Pseudonymizer()
    monkeypatch.setattr("khmer_pii.pseudonym.secrets.token_hex", lambda size: "aaaaaaaa")
    existing = vault._token_for("PERSON", "first value", "")
    assert existing == "<PERSON_aaaaaaaa>"

    suffixes = iter(["aaaaaaaa", "bbbbbbbb"])
    monkeypatch.setattr("khmer_pii.pseudonym.secrets.token_hex", lambda size: next(suffixes))
    fresh = vault._token_for("PERSON", "second value", "")

    assert fresh == "<PERSON_bbbbbbbb>"
    assert vault.mapping[existing] == ("PERSON", "first value")
    assert vault.mapping[fresh] == ("PERSON", "second value")
    assert vault._token_for("PERSON", "second value", "") == fresh


def test_token_generation_avoids_literal_token_in_input_text(monkeypatch):
    suffixes = iter(["deadbeef", "cafebabe"])
    monkeypatch.setattr("khmer_pii.pseudonym.secrets.token_hex", lambda size: next(suffixes))
    text = "abcd <THING_deadbeef>"
    vault = Pseudonymizer()
    result = vault.pseudonymize_results(text, [RecognizerResult("THING", 0, 4, 0.8)])

    assert result.items[0].text == "<THING_cafebabe>"
    assert result.text == "<THING_cafebabe> <THING_deadbeef>"
    assert vault.mapping["<THING_cafebabe>"] == ("THING", "abcd")


def test_round_trip_with_phone_person_email_national_id_and_dob():
    vault = Pseudonymizer()
    result = vault.pseudonymize(ROUND_TRIP_TEXT)

    entity_types = {item.entity_type for item in result.items}
    assert entity_types == {
        "PERSON",
        "PHONE_NUMBER",
        "EMAIL_ADDRESS",
        "KH_NATIONAL_ID",
        "DATE_OF_BIRTH",
    }
    assert vault.rehydrate(result.text) == ROUND_TRIP_TEXT
    for original in (
        "សុខ ដារា",
        "012 345 678",
        "sok.dara@example.com",
        "០២៣៤៥៦៧៨៩",
        "05/03/1990",
    ):
        assert original not in result.text


def test_repeated_value_maps_to_same_token_and_both_occurrences_are_items():
    text = "លោក សុខ ដារា និង លោក សុខ ដារា"
    vault = Pseudonymizer()
    result = vault.pseudonymize(text)

    assert len(result.items) == 2
    assert result.items[0].text == result.items[1].text
    assert result.text.count(result.items[0].text) == 2
    assert vault.rehydrate(result.text) == text


def test_tokens_do_not_contain_original_values():
    vault = Pseudonymizer()
    result = vault.pseudonymize(ROUND_TRIP_TEXT)
    for item in result.items:
        assert TOKEN_PATTERN.fullmatch(item.text)
        assert item.text not in ROUND_TRIP_TEXT


def test_item_offsets_slice_token_out_of_pseudonymized_text():
    vault = Pseudonymizer()
    result = vault.pseudonymize(ROUND_TRIP_TEXT)

    assert result.items
    for item in result.items:
        assert result.text[item.start : item.end] == item.text
        assert item.operator == "pseudonymize"


def test_unknown_token_like_text_is_unchanged_after_rehydrate():
    vault = Pseudonymizer()
    result = vault.pseudonymize(TEXT)
    unknown = "<PERSON_00000000>"
    combined = f"{result.text} {unknown}"

    restored = vault.rehydrate(combined)
    assert restored == f"{TEXT} {unknown}"


def test_entity_filter_excludes_non_requested_types():
    text = "លោក សុខ ដារា ទូរសព្ទ 012 345 678"
    vault = Pseudonymizer()
    result = vault.pseudonymize(text, entities=["PHONE_NUMBER"])

    assert [item.entity_type for item in result.items] == ["PHONE_NUMBER"]
    assert "សុខ ដារា" in result.text
    assert "012 345 678" not in result.text
    assert vault.rehydrate(result.text) == text


def test_overlapping_spans_produce_one_union_token_without_leftover_value():
    text = "abcdefghij"
    results = [
        RecognizerResult("ADDRESS", 0, 6, 0.5),
        RecognizerResult("PHONE_NUMBER", 4, 10, 0.9),
    ]
    vault = Pseudonymizer()
    result = vault.pseudonymize_results(text, results)

    assert len(result.items) == 1
    item = result.items[0]
    assert item.entity_type == "PHONE_NUMBER"
    assert item.text == result.text
    assert "abcdef" not in result.text
    assert "efghij" not in result.text
    assert vault.mapping[item.text] == ("PHONE_NUMBER", text)
    assert vault.rehydrate(result.text) == text


def test_redact_does_not_require_or_create_a_vault(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = redact(TEXT)
    assert result.text == "លោក <PERSON> ទូរសព្ទ <PHONE_NUMBER>"
    assert list(tmp_path.iterdir()) == []


def test_pseudonymize_blank_text_returns_unchanged_result():
    vault = Pseudonymizer()
    for text in ("", "   \n\t "):
        result = vault.pseudonymize(text)
        assert isinstance(result, EngineResult)
        assert result.text == text
        assert result.items == []
    assert vault.items() == []


def test_pseudonymize_and_rehydrate_reject_non_string_text():
    vault = Pseudonymizer()
    with pytest.raises(TypeError):
        vault.pseudonymize(123)
    with pytest.raises(TypeError):
        vault.rehydrate(123)


def test_module_level_helpers_delegate_and_validate_vault():
    vault = Pseudonymizer()
    result = pseudonymize(TEXT, vault)
    assert result.text != TEXT
    assert rehydrate(result.text, vault) == TEXT

    with pytest.raises(TypeError):
        pseudonymize(TEXT, {})
    with pytest.raises(TypeError):
        rehydrate(TEXT, object())


def test_module_level_helpers_are_exported():
    import khmer_pii

    assert khmer_pii.Pseudonymizer is Pseudonymizer
    assert khmer_pii.pseudonymize is pseudonymize
    assert khmer_pii.rehydrate is rehydrate
    for name in ("Pseudonymizer", "pseudonymize", "rehydrate"):
        assert name in khmer_pii.__all__


def test_save_and_load_round_trip(tmp_path):
    vault = Pseudonymizer()
    result = vault.pseudonymize(ROUND_TRIP_TEXT)
    path = tmp_path / "vault.json"
    vault.save(path)

    loaded = Pseudonymizer.load(path)
    assert dict(loaded.mapping) == dict(vault.mapping)
    assert loaded.items() == vault.items()
    assert loaded.rehydrate(result.text) == ROUND_TRIP_TEXT


def test_save_accepts_string_path_and_is_0600(tmp_path):
    vault = Pseudonymizer()
    vault.pseudonymize(TEXT)
    path = tmp_path / "vault.json"
    vault.save(str(path))

    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    loaded = Pseudonymizer.load(str(path))
    assert dict(loaded.mapping) == dict(vault.mapping)


def test_save_overwrites_existing_file_and_keeps_0600(tmp_path):
    path = tmp_path / "vault.json"
    path.write_text("old content that is longer", encoding="utf-8")
    path.chmod(0o644)

    vault = Pseudonymizer()
    vault.pseudonymize(TEXT)
    vault.save(path)

    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["version"] == 1
    assert len(payload["tokens"]) == 2
    assert sorted(tmp_path.iterdir()) == [path]


def test_save_failure_preserves_existing_file_and_cleans_temp(tmp_path, monkeypatch):
    path = tmp_path / "vault.json"
    path.write_text("original", encoding="utf-8")

    def fail_replace(source, target):
        raise OSError("replace failed")

    monkeypatch.setattr("khmer_pii.pseudonym.os.replace", fail_replace)
    vault = Pseudonymizer()
    vault.pseudonymize(TEXT)
    with pytest.raises(OSError, match="replace failed"):
        vault.save(path)

    assert path.read_text(encoding="utf-8") == "original"
    assert sorted(tmp_path.iterdir()) == [path]


def test_save_parent_directory_must_exist(tmp_path):
    vault = Pseudonymizer()
    with pytest.raises(OSError):
        vault.save(tmp_path / "missing" / "vault.json")
    assert not (tmp_path / "missing").exists()


def test_load_missing_file_raises_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        Pseudonymizer.load(tmp_path / "missing.json")


def test_load_does_not_change_permissions(tmp_path):
    vault = Pseudonymizer()
    path = tmp_path / "vault.json"
    vault.save(path)
    path.chmod(0o644)

    Pseudonymizer.load(path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o644


@pytest.mark.parametrize(
    "content",
    [
        "{not json",
        "[]",
        '"string"',
        json.dumps({"tokens": {}}),
        json.dumps({"version": "1", "tokens": {}}),
        json.dumps({"version": True, "tokens": {}}),
        json.dumps({"version": 2, "tokens": {}}),
        json.dumps({"version": 1}),
        json.dumps({"version": 1, "tokens": []}),
        json.dumps({"version": 1, "tokens": {"<PERSON_deadbeef>": "not an object"}}),
        json.dumps({"version": 1, "tokens": {"<PERSON_deadbeef>": {"entity_type": "PERSON"}}}),
        json.dumps({"version": 1, "tokens": {"<PERSON_deadbeef>": {"value": "x"}}}),
        json.dumps(
            {"version": 1, "tokens": {"<PERSON_deadbeef>": {"entity_type": "PERSON", "value": ""}}}
        ),
        json.dumps(
            {
                "version": 1,
                "tokens": {"<PERSON_deadbeef>": {"entity_type": "PERSON", "value": "   "}},
            }
        ),
        json.dumps(
            {"version": 1, "tokens": {"<PERSON_deadbeef>": {"entity_type": "PERSON", "value": 5}}}
        ),
        json.dumps(
            {"version": 1, "tokens": {"<PERSON_deadbeef>": {"entity_type": 5, "value": "x"}}}
        ),
        json.dumps({"version": 1, "tokens": {"": {"entity_type": "PERSON", "value": "x"}}}),
        (
            '{"version": 1, "tokens": {'
            '"<PERSON_aaaaaaaa>": {"entity_type": "PERSON", "value": "one"}, '
            '"<PERSON_aaaaaaaa>": {"entity_type": "PERSON", "value": "two"}}}'
        ),
        json.dumps(
            {
                "version": 1,
                "tokens": {
                    "<PERSON_aaaaaaaa>": {"entity_type": "PERSON", "value": "same"},
                    "<PERSON_bbbbbbbb>": {"entity_type": "PERSON", "value": "same"},
                },
            }
        ),
    ],
)
def test_load_rejects_malformed_vault(tmp_path, content):
    path = tmp_path / "vault.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError):
        Pseudonymizer.load(path)


def test_load_rejects_invalid_utf8(tmp_path):
    path = tmp_path / "vault.json"
    path.write_bytes(b"\xff\xfe")
    with pytest.raises(ValueError):
        Pseudonymizer.load(path)


def test_load_allows_same_value_under_different_entity_types(tmp_path):
    payload = {
        "version": 1,
        "tokens": {
            "<PERSON_aaaaaaaa>": {"entity_type": "PERSON", "value": "same"},
            "<ORGANIZATION_bbbbbbbb>": {
                "entity_type": "ORGANIZATION",
                "value": "same",
            },
        },
    }
    path = tmp_path / "vault.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    vault = Pseudonymizer.load(path)
    assert dict(vault.mapping) == {
        "<PERSON_aaaaaaaa>": ("PERSON", "same"),
        "<ORGANIZATION_bbbbbbbb>": ("ORGANIZATION", "same"),
    }


@pytest.mark.parametrize(
    ("text", "result", "match"),
    [
        ("abcdef", RecognizerResult("PERSON", 4, 2, 0.8), "out of range"),
        ("abcdef", RecognizerResult("PERSON", -1, 2, 0.8), "out of range"),
        ("abcdef", RecognizerResult("PERSON", 0, 7, 0.8), "out of range"),
        ("abcdef", RecognizerResult("PERSON", 2, 2, 0.8), "out of range"),
        ("abcdef", RecognizerResult("PERSON", True, 3, 0.8), "start must be an integer"),
        ("abcdef", RecognizerResult("PERSON", 0, False, 0.8), "end must be an integer"),
        ("a   b", RecognizerResult("PERSON", 1, 4, 0.8), "non-whitespace"),
        ("abcdef", RecognizerResult("", 0, 2, 0.8), "entity_type"),
        ("abcdef", RecognizerResult("PERSON-NUMBER", 0, 2, 0.8), "entity_type"),
        ("abcdef", RecognizerResult("person", 0, 2, 0.8), "entity_type"),
    ],
)
def test_pseudonymize_results_rejects_invalid_result_spans(text, result, match):
    vault = Pseudonymizer()
    with pytest.raises(ValueError, match=match):
        vault.pseudonymize_results(text, [result])
    assert len(vault) == 0


def test_pseudonymize_results_validates_before_mutating_vault():
    vault = Pseudonymizer()
    results = [
        RecognizerResult("PERSON", 0, 1, 0.8),
        RecognizerResult("PERSON", 2, 2, 0.8),
    ]
    with pytest.raises(ValueError, match="out of range"):
        vault.pseudonymize_results("ab", results)
    assert len(vault) == 0


@pytest.mark.parametrize(
    "tokens",
    [
        {"a": {"entity_type": "PERSON", "value": "x"}},
        {"<PERSON_deadbeef>\n": {"entity_type": "PERSON", "value": "x"}},
        {"<PERSON_DEADBEEF>": {"entity_type": "PERSON", "value": "x"}},
        {"<PERSON_deadbeef>": {"entity_type": "PERSON", "value": " \n "}},
        {"<PERSON_deadbeef>": {"entity_type": "PHONE_NUMBER", "value": "x"}},
        {"<PERSON_deadbeef>": {"entity_type": "person", "value": "x"}},
        {"<PERSON_deadbeef>": {"entity_type": "PERSON!", "value": "x"}},
    ],
)
def test_load_rejects_invalid_token_keys_and_entity_types(tmp_path, tokens):
    path = tmp_path / "vault.json"
    path.write_text(json.dumps({"version": 1, "tokens": tokens}), encoding="utf-8")
    with pytest.raises(ValueError):
        Pseudonymizer.load(path)


@pytest.mark.parametrize(
    ("token", "entry"),
    [
        ("a", ("PERSON", "value")),
        ("<PERSON_deadbeef>\n", ("PERSON", "value")),
        ("<PERSON_DEADBEEF>", ("PERSON", "value")),
        ("<PERSON_deadbeef>", ("PHONE_NUMBER", "value")),
        ("<PERSON_deadbeef>", ("person", "value")),
        ("<PERSON_deadbeef>", ("PERSON", "   ")),
    ],
)
def test_save_rejects_invalid_state_before_replacing_vault(tmp_path, token, entry):
    vault = Pseudonymizer()
    vault._by_token[token] = entry
    path = tmp_path / "vault.json"
    path.write_text("original", encoding="utf-8")
    with pytest.raises(ValueError):
        vault.save(path)
    assert path.read_text(encoding="utf-8") == "original"
    assert sorted(tmp_path.iterdir()) == [path]


def test_save_rejects_inconsistent_internal_mapping(tmp_path):
    vault = Pseudonymizer()
    token = vault._token_for("PERSON", "value", "")
    entity_type, value = vault._by_token[token]
    vault._by_value[(entity_type, value)] = token + "x"
    path = tmp_path / "vault.json"
    path.write_text("original", encoding="utf-8")
    with pytest.raises(ValueError):
        vault.save(path)
    assert path.read_text(encoding="utf-8") == "original"
    assert sorted(tmp_path.iterdir()) == [path]


def test_save_rejects_extra_internal_value_mapping(tmp_path):
    vault = Pseudonymizer()
    vault._token_for("PERSON", "value", "")
    vault._by_value[("PHONE_NUMBER", "other")] = "<PHONE_NUMBER_deadbeef>"
    path = tmp_path / "vault.json"
    path.write_text("original", encoding="utf-8")
    with pytest.raises(ValueError):
        vault.save(path)
    assert path.read_text(encoding="utf-8") == "original"


def test_load_rejects_vault_over_size_cap(tmp_path, monkeypatch):
    path = tmp_path / "vault.json"
    path.write_text(json.dumps({"version": 1, "tokens": {}}), encoding="utf-8")
    monkeypatch.setattr("khmer_pii.pseudonym.MAX_VAULT_BYTES", 5)
    with pytest.raises(ValueError, match="maximum"):
        Pseudonymizer.load(path)


def test_save_rejects_vault_over_size_cap_and_load_rejects_same_content(tmp_path, monkeypatch):
    vault = Pseudonymizer()
    vault._token_for("PERSON", "value", "")
    path = tmp_path / "vault.json"
    vault.save(path)
    original = path.read_bytes()

    monkeypatch.setattr("khmer_pii.pseudonym.MAX_VAULT_BYTES", len(original))
    vault.save(path)
    assert path.read_bytes() == original

    monkeypatch.setattr("khmer_pii.pseudonym.MAX_VAULT_BYTES", len(original) - 1)
    with pytest.raises(ValueError, match="exceeds maximum of"):
        vault.save(path)
    assert path.read_bytes() == original
    assert sorted(tmp_path.iterdir()) == [path]

    with pytest.raises(ValueError, match="exceeds maximum of"):
        Pseudonymizer.load(path)


def test_generated_tokens_still_round_trip_with_vault_validation(tmp_path):
    vault = Pseudonymizer()
    vault.pseudonymize(TEXT)
    assert all(TOKEN_PATTERN.fullmatch(token) for token in vault.mapping)
    path = tmp_path / "vault.json"
    vault.save(path)
    loaded = Pseudonymizer.load(path)
    assert loaded.items() == vault.items()
