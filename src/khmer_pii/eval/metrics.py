"""Fixture loading, validation, and exact-match evaluation metrics."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from .. import profiles

GROUPS = ("km", "mixed", "en", "negative")
KNOWN_TYPES = (
    "PERSON",
    "PHONE_NUMBER",
    "EMAIL_ADDRESS",
    "ADDRESS",
    "KH_NATIONAL_ID",
    "KH_BANK_ACCOUNT",
    "KH_PASSPORT",
    "DATE_OF_BIRTH",
)


class FixtureError(ValueError):
    """Raised when fixtures or gold labels are invalid."""


@dataclass
class FixtureSet:
    root: Path
    fixtures: list[str]
    texts: dict[str, str]
    gold: list[dict]
    group_of: dict[str, str]


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise FixtureError(message)


def load_fixtures(fixtures_dir: str | Path) -> FixtureSet:
    """Load fixtures and validate every gold span against the fixture text."""
    root = Path(fixtures_dir)
    _require(root.is_dir(), f"Fixtures directory not found: {root}")
    gold_path = root / "gold.jsonl"
    _require(gold_path.is_file(), f"Gold labels not found: {gold_path}")

    fixture_paths = sorted(
        path
        for path in root.rglob("*")
        if path.is_file() and path != gold_path and not path.name.startswith(".")
    )
    _require(bool(fixture_paths), f"No fixture files found under {root}")

    fixtures: list[str] = []
    texts: dict[str, str] = {}
    group_of: dict[str, str] = {}
    for path in fixture_paths:
        relative = path.relative_to(root).as_posix()
        group = relative.split("/", 1)[0] if "/" in relative else ""
        _require(
            group in GROUPS,
            f"{path}: fixture must live under one of {', '.join(GROUPS)}/",
        )
        limit = profiles.MAX_TEXT_LENGTH
        try:
            size = path.stat().st_size
        except OSError:
            size = None
        _require(
            size is None or size <= limit * 4,
            f"{path}: file size exceeds maximum analyzer input ({limit} characters)",
        )
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise FixtureError(f"{path}: cannot read fixture: {exc}") from exc
        try:
            profiles._validate_text_length(text)
        except ValueError as exc:
            raise FixtureError(f"{path}: {exc}") from exc
        texts[relative] = text
        fixtures.append(relative)
        group_of[relative] = group

    try:
        gold_text = gold_path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise FixtureError(f"{gold_path}: cannot read gold labels: {exc}") from exc

    gold: list[dict] = []
    for line_number, raw in enumerate(gold_text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise FixtureError(f"{gold_path}: line {line_number}: invalid JSON: {exc}") from exc
        _require(
            isinstance(record, dict),
            f"{gold_path}: line {line_number}: expected a JSON object",
        )
        for key in ("fixture", "type", "start", "end", "value"):
            _require(
                key in record,
                f"{gold_path}: line {line_number}: missing required key {key!r}",
            )
        fixture = record["fixture"]
        _require(
            isinstance(fixture, str) and fixture in texts,
            f"{gold_path}: line {line_number}: unknown fixture {fixture!r}",
        )
        _require(
            isinstance(record["type"], str) and record["type"],
            f"{gold_path}: line {line_number}: type must be a non-empty string",
        )
        start, end = record["start"], record["end"]
        _require(
            isinstance(start, int) and not isinstance(start, bool),
            f"{gold_path}: line {line_number}: start must be an integer",
        )
        _require(
            isinstance(end, int) and not isinstance(end, bool),
            f"{gold_path}: line {line_number}: end must be an integer",
        )
        text = texts[fixture]
        _require(
            0 <= start < end <= len(text),
            f"{gold_path}: line {line_number}: span [{start}, {end}) is out of range "
            f"for {fixture} (length {len(text)})",
        )
        _require(
            isinstance(record["value"], str),
            f"{gold_path}: line {line_number}: value must be a string",
        )
        _require(
            text[start:end] == record["value"],
            f"{gold_path}: line {line_number}: text[{start}:{end}] is "
            f"{text[start:end]!r}, expected {record['value']!r}",
        )
        _require(
            group_of[fixture] != "negative",
            f"{gold_path}: line {line_number}: negative fixtures must not have gold labels",
        )
        gold.append(
            {
                "fixture": fixture,
                "type": record["type"],
                "start": start,
                "end": end,
                "value": record["value"],
                "line": line_number,
            }
        )

    # Gold entities of different types must not overlap.
    by_fixture: dict[str, list[dict]] = {}
    for record in gold:
        by_fixture.setdefault(record["fixture"], []).append(record)
    for fixture, records in by_fixture.items():
        ordered = sorted(records, key=lambda item: (item["start"], item["end"]))
        for index, first in enumerate(ordered):
            for second in ordered[index + 1 :]:
                if second["start"] >= first["end"]:
                    break
                if first["type"] != second["type"]:
                    raise FixtureError(
                        f"{gold_path}: lines {first['line']} and {second['line']}: "
                        f"gold entities of different types overlap in {fixture}"
                    )

    return FixtureSet(root=root, fixtures=fixtures, texts=texts, gold=gold, group_of=group_of)


def _dedupe_exact(results: Iterable) -> list:
    best: dict[tuple[int, int], object] = {}
    for result in results:
        key = (int(result.start), int(result.end))
        existing = best.get(key)
        if existing is None or float(result.score) > float(existing.score):
            best[key] = result
    return sorted(best.values(), key=lambda item: (item.start, item.end, -float(item.score)))


def _prf(tp: int, fp: int, fn: int) -> dict:
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def _overlaps(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return a_start < b_end and b_start < a_end


def score_predictions(fixture_set: FixtureSet, predictions: dict[str, list]) -> dict:
    """Score predictions against gold spans using exact-match rules."""
    gold_by_fixture: dict[str, list[dict]] = {}
    for record in fixture_set.gold:
        gold_by_fixture.setdefault(record["fixture"], []).append(record)

    types_seen: set[str] = {record["type"] for record in fixture_set.gold}
    type_counts: dict[str, dict[str, int]] = {}

    def counts(entity_type: str) -> dict[str, int]:
        return type_counts.setdefault(entity_type, {"tp": 0, "fp": 0, "fn": 0})

    group_counts: dict[str, dict[str, int]] = {
        group: {"tp": 0, "fp": 0, "fn": 0} for group in GROUPS
    }
    negative_fixtures: list[dict] = []
    missed_gold: list[dict] = []
    partial_overlaps: list[dict] = []
    confusion_counts: dict[str, int] = {}
    confusion_overlaps: list[dict] = []

    for fixture in fixture_set.fixtures:
        raw_predictions = list(predictions.get(fixture, []))
        for prediction in raw_predictions:
            types_seen.add(prediction.entity_type)
        deduped = _dedupe_exact(raw_predictions)
        golds = gold_by_fixture.get(fixture, [])
        matched = [False] * len(golds)
        group = fixture_set.group_of[fixture]

        for prediction in deduped:
            p_type = prediction.entity_type
            p_start, p_end = int(prediction.start), int(prediction.end)
            exact_index = next(
                (
                    index
                    for index, gold in enumerate(golds)
                    if not matched[index]
                    and gold["type"] == p_type
                    and gold["start"] == p_start
                    and gold["end"] == p_end
                ),
                None,
            )
            if exact_index is not None:
                matched[exact_index] = True
                counts(p_type)["tp"] += 1
                group_counts[group]["tp"] += 1
                continue

            counts(p_type)["fp"] += 1
            group_counts[group]["fp"] += 1

            overlapping = [
                gold for gold in golds if _overlaps(gold["start"], gold["end"], p_start, p_end)
            ]
            same_type = [gold for gold in overlapping if gold["type"] == p_type]
            if same_type:
                partial_overlaps.append(
                    {
                        "fixture": fixture,
                        "type": p_type,
                        "prediction": {"start": p_start, "end": p_end},
                        "gold": [
                            {"start": gold["start"], "end": gold["end"]} for gold in same_type
                        ],
                    }
                )
            for gold in overlapping:
                if gold["type"] == p_type:
                    continue
                key = f"{gold['type']}->{p_type}"
                confusion_counts[key] = confusion_counts.get(key, 0) + 1
                confusion_overlaps.append(
                    {
                        "fixture": fixture,
                        "gold_type": gold["type"],
                        "pred_type": p_type,
                        "gold_start": gold["start"],
                        "gold_end": gold["end"],
                        "pred_start": p_start,
                        "pred_end": p_end,
                    }
                )

        for index, gold in enumerate(golds):
            if matched[index]:
                continue
            counts(gold["type"])["fn"] += 1
            group_counts[group]["fn"] += 1
            missed_gold.append(
                {
                    "fixture": fixture,
                    "type": gold["type"],
                    "start": gold["start"],
                    "end": gold["end"],
                    "value": gold["value"],
                }
            )

        if group == "negative":
            text_length = len(fixture_set.texts[fixture])
            false_positive_count = len(deduped)
            negative_fixtures.append(
                {
                    "fixture": fixture,
                    "false_positives": false_positive_count,
                    "characters": text_length,
                    "per_1000_chars": round(false_positive_count / text_length * 1000, 4)
                    if text_length
                    else 0.0,
                    "predictions": [
                        {
                            "type": prediction.entity_type,
                            "start": int(prediction.start),
                            "end": int(prediction.end),
                            "score": round(float(prediction.score), 4),
                        }
                        for prediction in deduped
                    ],
                }
            )

    per_type = {
        entity_type: _prf(
            type_counts.get(entity_type, {}).get("tp", 0),
            type_counts.get(entity_type, {}).get("fp", 0),
            type_counts.get(entity_type, {}).get("fn", 0),
        )
        for entity_type in sorted(types_seen)
    }

    total_tp = sum(item["tp"] for item in per_type.values())
    total_fp = sum(item["fp"] for item in per_type.values())
    total_fn = sum(item["fn"] for item in per_type.values())
    micro = _prf(total_tp, total_fp, total_fn)

    if per_type:
        macro = {
            "precision": round(
                sum(item["precision"] for item in per_type.values()) / len(per_type), 4
            ),
            "recall": round(sum(item["recall"] for item in per_type.values()) / len(per_type), 4),
            "f1": round(sum(item["f1"] for item in per_type.values()) / len(per_type), 4),
        }
    else:
        macro = {"precision": 0.0, "recall": 0.0, "f1": 0.0}

    per_group = {}
    for group in GROUPS:
        group_fixtures = [f for f in fixture_set.fixtures if fixture_set.group_of[f] == group]
        if not group_fixtures:
            continue
        entry = _prf(
            group_counts[group]["tp"],
            group_counts[group]["fp"],
            group_counts[group]["fn"],
        )
        entry["fixtures"] = len(group_fixtures)
        per_group[group] = entry

    return {
        "summary": {
            "fixtures": len(fixture_set.fixtures),
            "gold_entities": len(fixture_set.gold),
            "predictions": sum(len(v) for v in predictions.values()),
            "micro": micro,
            "macro": macro,
        },
        "per_type": per_type,
        "per_group": per_group,
        "negative_fixtures": negative_fixtures,
        "confusion_matrix": {
            "counts": dict(sorted(confusion_counts.items())),
            "overlaps": confusion_overlaps,
        },
        "partial_overlaps": partial_overlaps,
        "missed_gold": missed_gold,
    }


def run_eval(
    fixtures_dir: str | Path,
    analyze_fn: Callable[[str], list],
    profile: str | None = None,
) -> dict:
    """Run ``analyze_fn`` over every fixture and score the results."""
    fixture_set = load_fixtures(fixtures_dir)
    predictions: dict[str, list] = {}
    for fixture in fixture_set.fixtures:
        text = fixture_set.texts[fixture]
        results = list(analyze_fn(text))
        for result in results:
            _require(
                0 <= int(result.start) <= int(result.end) <= len(text),
                f"{fixture}: prediction span [{result.start}, {result.end}) is out of range",
            )
        predictions[fixture] = results

    report = score_predictions(fixture_set, predictions)
    if profile is not None:
        report["profile"] = profile
    return report


def render_table(report: dict, profile: str | None = None) -> str:
    """Render a concise Markdown summary table for the terminal."""
    lines: list[str] = []
    heading = f"## {profile}" if profile else "## evaluation"
    lines.append(heading)
    lines.append("")
    lines.append("| Entity | TP | FP | FN | Precision | Recall | F1 |")
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for entity_type, metrics in report["per_type"].items():
        lines.append(
            f"| {entity_type} | {metrics['tp']} | {metrics['fp']} | {metrics['fn']} | "
            f"{metrics['precision']:.3f} | {metrics['recall']:.3f} | {metrics['f1']:.3f} |"
        )
    micro = report["summary"]["micro"]
    lines.append(
        f"| **micro** | {micro['tp']} | {micro['fp']} | {micro['fn']} | "
        f"{micro['precision']:.3f} | {micro['recall']:.3f} | {micro['f1']:.3f} |"
    )
    lines.append("")
    lines.append(
        f"Fixtures: {report['summary']['fixtures']}, "
        f"gold entities: {report['summary']['gold_entities']}, "
        f"missed: {len(report['missed_gold'])}"
    )
    return "\n".join(lines)
