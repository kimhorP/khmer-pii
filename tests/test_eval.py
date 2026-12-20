import json
from pathlib import Path

import pytest
from presidio_analyzer import RecognizerResult

from khmer_pii.eval.metrics import (
    FixtureError,
    FixtureSet,
    load_fixtures,
    score_predictions,
)

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


def test_real_fixtures_validate():
    fixture_set = load_fixtures(FIXTURES_DIR)
    assert len(fixture_set.fixtures) >= 25
    assert len(fixture_set.gold) >= 60
    for record in fixture_set.gold:
        text = fixture_set.texts[record["fixture"]]
        assert text[record["start"] : record["end"]] == record["value"]
    groups = {fixture_set.group_of[name] for name in fixture_set.fixtures}
    assert groups == {"km", "mixed", "en", "negative"}


def _fixture_set() -> FixtureSet:
    text = "Alice 012345678 Bob"
    return FixtureSet(
        root=Path("."),
        fixtures=["km/a.txt"],
        texts={"km/a.txt": text},
        gold=[
            {"fixture": "km/a.txt", "type": "PERSON", "start": 0, "end": 5, "value": "Alice"},
            {
                "fixture": "km/a.txt",
                "type": "PHONE_NUMBER",
                "start": 6,
                "end": 15,
                "value": "012345678",
            },
            {"fixture": "km/a.txt", "type": "PERSON", "start": 16, "end": 19, "value": "Bob"},
        ],
        group_of={"km/a.txt": "km"},
    )


def test_score_predictions_counts_exact_matches_and_misses():
    fixture_set = _fixture_set()
    predictions = {
        "km/a.txt": [
            RecognizerResult("PERSON", 0, 5, 0.7),
            RecognizerResult("PHONE_NUMBER", 6, 15, 0.8),
            RecognizerResult("PERSON", 16, 18, 0.5),
            RecognizerResult("PHONE_NUMBER", 16, 19, 0.5),
        ]
    }
    report = score_predictions(fixture_set, predictions)

    person = report["per_type"]["PERSON"]
    assert (person["tp"], person["fp"], person["fn"]) == (1, 1, 1)
    assert person["precision"] == 0.5
    assert person["recall"] == 0.5
    assert person["f1"] == 0.5

    phone = report["per_type"]["PHONE_NUMBER"]
    assert (phone["tp"], phone["fp"], phone["fn"]) == (1, 1, 0)
    assert phone["precision"] == 0.5
    assert phone["recall"] == 1.0

    micro = report["summary"]["micro"]
    assert (micro["tp"], micro["fp"], micro["fn"]) == (2, 2, 1)
    assert micro["precision"] == 0.5
    assert micro["recall"] == pytest.approx(2 / 3, rel=1e-3)

    assert len(report["partial_overlaps"]) == 1
    assert report["partial_overlaps"][0]["type"] == "PERSON"
    assert report["confusion_matrix"]["counts"] == {"PERSON->PHONE_NUMBER": 1}
    assert [item["value"] for item in report["missed_gold"]] == ["Bob"]


def test_score_predictions_dedupes_exact_spans_before_scoring():
    fixture_set = _fixture_set()
    predictions = {
        "km/a.txt": [
            RecognizerResult("PERSON", 0, 5, 0.5),
            RecognizerResult("PERSON", 0, 5, 0.9),
            RecognizerResult("PHONE_NUMBER", 6, 15, 0.8),
            RecognizerResult("PERSON", 16, 19, 0.6),
        ]
    }
    report = score_predictions(fixture_set, predictions)
    person = report["per_type"]["PERSON"]
    assert (person["tp"], person["fp"], person["fn"]) == (2, 0, 0)
    assert report["summary"]["micro"]["fp"] == 0


def test_score_predictions_negative_fixture_false_positives():
    text = "no pii here"
    fixture_set = FixtureSet(
        root=Path("."),
        fixtures=["negative/b.txt"],
        texts={"negative/b.txt": text},
        gold=[],
        group_of={"negative/b.txt": "negative"},
    )
    predictions = {"negative/b.txt": [RecognizerResult("PERSON", 0, 2, 0.3)]}
    report = score_predictions(fixture_set, predictions)
    assert report["negative_fixtures"][0]["false_positives"] == 1
    assert report["negative_fixtures"][0]["per_1000_chars"] == pytest.approx(
        1 / len(text) * 1000, rel=1e-3
    )
    assert report["per_type"]["PERSON"]["fp"] == 1


def _write_fixture(tmp_path: Path, fixture_text: str, gold_lines: list[str]) -> Path:
    fixtures = tmp_path / "fixtures"
    (fixtures / "km").mkdir(parents=True)
    (fixtures / "km" / "a.txt").write_text(fixture_text, encoding="utf-8")
    (fixtures / "gold.jsonl").write_text("\n".join(gold_lines) + "\n", encoding="utf-8")
    return fixtures


def test_validation_rejects_mismatched_gold_span(tmp_path):
    gold = [
        json.dumps(
            {"fixture": "km/a.txt", "type": "PERSON", "start": 0, "end": 5, "value": "Alice"}
        )
    ]
    fixtures = _write_fixture(tmp_path, "Bob 12345", gold)
    with pytest.raises(FixtureError, match=r"line 1"):
        load_fixtures(fixtures)


def test_validation_rejects_overlapping_different_types(tmp_path):
    text = "Alice 012345678"
    gold = [
        json.dumps(
            {"fixture": "km/a.txt", "type": "PERSON", "start": 0, "end": 5, "value": "Alice"}
        ),
        json.dumps(
            {"fixture": "km/a.txt", "type": "PHONE_NUMBER", "start": 0, "end": 5, "value": "Alice"}
        ),
    ]
    fixtures = _write_fixture(tmp_path, text, gold)
    with pytest.raises(FixtureError, match="overlap"):
        load_fixtures(fixtures)


def test_validation_rejects_gold_on_negative_fixture(tmp_path):
    fixtures = tmp_path / "fixtures"
    (fixtures / "negative").mkdir(parents=True)
    (fixtures / "negative" / "n.txt").write_text("hello", encoding="utf-8")
    gold = [
        json.dumps(
            {"fixture": "negative/n.txt", "type": "PERSON", "start": 0, "end": 5, "value": "hello"}
        )
    ]
    (fixtures / "gold.jsonl").write_text("\n".join(gold) + "\n", encoding="utf-8")
    with pytest.raises(FixtureError, match="negative"):
        load_fixtures(fixtures)


def test_validation_rejects_unknown_fixture_and_bad_json(tmp_path):
    fixtures = _write_fixture(
        tmp_path,
        "hello",
        [
            json.dumps(
                {
                    "fixture": "km/missing.txt",
                    "type": "PERSON",
                    "start": 0,
                    "end": 5,
                    "value": "hello",
                }
            )
        ],
    )
    with pytest.raises(FixtureError, match="unknown fixture"):
        load_fixtures(fixtures)

    fixtures2 = _write_fixture(tmp_path / "second", "hello", ["{not json"])
    with pytest.raises(FixtureError, match="invalid JSON"):
        load_fixtures(fixtures2)


def test_validation_rejects_span_out_of_range(tmp_path):
    gold = [
        json.dumps(
            {"fixture": "km/a.txt", "type": "PERSON", "start": 0, "end": 50, "value": "hello"}
        )
    ]
    fixtures = _write_fixture(tmp_path, "hello", gold)
    with pytest.raises(FixtureError, match="out of range"):
        load_fixtures(fixtures)
