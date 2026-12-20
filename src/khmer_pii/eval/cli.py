"""Command line interface for detection and evaluation."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path

import spacy
from presidio_analyzer import AnalyzerEngine
from presidio_analyzer.nlp_engine import SpacyNlpEngine

from .metrics import FixtureError, render_table, run_eval

PROFILE_CHOICES = ("khmer", "english", "bilingual")


def _spacy_engine(model_name: str) -> SpacyNlpEngine:
    if not (spacy.util.is_package(model_name) or Path(model_name).exists()):
        raise RuntimeError(
            f"spaCy model {model_name!r} is not installed. Install it first or omit --spacy-model."
        )
    return SpacyNlpEngine(models=[{"lang_code": "en", "model_name": model_name}])


def _warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def _build_runner(profile: str, spacy_model: str | None) -> Callable[[str], list]:
    """Return a callable that analyzes text under the given CLI profile."""
    from khmer_pii import BilingualAnalyzer, build_analyzer
    from khmer_pii.recognizers import resolve_overlaps

    if profile == "khmer":
        analyzer = build_analyzer("khmer")

        def run_khmer(text: str) -> list:
            return resolve_overlaps(list(analyzer.analyze(text=text, language="km")))

        return run_khmer

    if profile == "english":
        if spacy_model:
            engine = _spacy_engine(spacy_model)
            analyzer = build_analyzer("english", nlp_engine=engine)
        else:
            _warn(
                "no --spacy-model supplied; the English side uses a blank engine, "
                "so English PERSON recall is limited"
            )
            analyzer = build_analyzer("english")

        def run_english(text: str) -> list:
            return resolve_overlaps(list(analyzer.analyze(text=text, language="en")))

        return run_english

    # bilingual
    english_analyzer = None
    if spacy_model:
        english_analyzer = AnalyzerEngine(
            nlp_engine=_spacy_engine(spacy_model), supported_languages=["en"]
        )
    else:
        _warn(
            "no --spacy-model supplied; the English side uses a blank engine, "
            "so English PERSON recall is limited"
        )
    bilingual = BilingualAnalyzer(english_analyzer=english_analyzer)
    return lambda text: bilingual.analyze(text)


def _detect(args: argparse.Namespace) -> int:
    path = Path(args.path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"error: cannot read {path}: {exc}", file=sys.stderr)
        return 1
    try:
        runner = _build_runner(args.profile, args.spacy_model)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    results = runner(text)
    for result in results:
        metadata = result.recognition_metadata or {}
        language = metadata.get("language")
        if language is None:
            language = "km" if args.profile == "khmer" else "en"
        payload = {
            "type": result.entity_type,
            "start": result.start,
            "end": result.end,
            "value": text[result.start : result.end],
            "score": round(float(result.score), 4),
            "recognizer": metadata.get("recognizer_name", ""),
            "language": language,
        }
        if args.json:
            print(json.dumps(payload, ensure_ascii=False))
        else:
            print(
                f"{payload['type']}\t{payload['start']}\t{payload['end']}\t"
                f"{payload['score']:.2f}\t{payload['value']}"
            )
    return 0


def _eval(args: argparse.Namespace) -> int:
    try:
        runner = _build_runner(args.profile, args.spacy_model)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    try:
        report = run_eval(args.fixtures_dir, runner, profile=args.profile)
    except FixtureError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(render_table(report, profile=args.profile))

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"\nWrote {out_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="khmer-pii",
        description="Khmer PII detection and evaluation.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    detect = subparsers.add_parser("detect", help="detect PII in a single text file")
    detect.add_argument("path", help="path to a UTF-8 text file")
    detect.add_argument("--profile", choices=PROFILE_CHOICES, default="khmer")
    detect.add_argument("--spacy-model", default=None, help="English spaCy model name or path")
    detect.add_argument("--json", action="store_true", help="print one JSON object per result")
    detect.set_defaults(func=_detect)

    evaluate = subparsers.add_parser("eval", help="evaluate detection on a fixture set")
    evaluate.add_argument("fixtures_dir", help="directory containing fixtures and gold.jsonl")
    evaluate.add_argument("--profile", choices=PROFILE_CHOICES, default="khmer")
    evaluate.add_argument("--spacy-model", default=None, help="English spaCy model name or path")
    evaluate.add_argument("--out", default=None, help="write the full JSON report to this path")
    evaluate.set_defaults(func=_eval)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
