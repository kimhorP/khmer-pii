"""Command line interface for detection, redaction, pseudonymization, demo, and evaluation."""

from __future__ import annotations

import argparse
import errno
import json
import os
import sys
from collections.abc import Callable
from pathlib import Path

from khmer_pii import profiles as _profiles
from khmer_pii._fileio import atomic_write_private
from khmer_pii.demo import serve
from khmer_pii.profiles import MAX_TEXT_LENGTH
from khmer_pii.pseudonym import Pseudonymizer
from khmer_pii.redact import STYLES, build_operators, redact_results

from .metrics import FixtureError, render_table, run_eval

PROFILE_CHOICES = ("khmer", "english", "bilingual")


def _text_limit() -> int:
    return min(MAX_TEXT_LENGTH, _profiles.MAX_TEXT_LENGTH)


def _check_text_length(text: str) -> None:
    limit = _text_limit()
    if len(text) > limit:
        raise ValueError(f"Text of length {len(text)} exceeds maximum of {limit} characters.")


def _read_utf8(path: Path) -> str:
    limit = _text_limit()
    try:
        size = path.stat().st_size
    except OSError:
        size = None
    if size is not None and size > limit * 4:
        raise ValueError(
            f"Input file is {size} bytes, exceeds maximum of {limit} characters of UTF-8 input."
        )
    text = path.read_bytes().decode("utf-8")
    _check_text_length(text)
    return text


def _write_out(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_private(path, data)


def _same_path(first: str, second: str) -> bool:
    return Path(first).resolve() == Path(second).resolve()


def _is_too_long_error(exc: Exception) -> bool:
    message = str(exc)
    return "exceeds maximum" in message or "[E088]" in message


def _analysis_error(exc: Exception) -> str:
    if _is_too_long_error(exc):
        return f"text is too long for the analyzer (limit {_text_limit()} characters)"
    return str(exc)


def _silence_broken_pipe() -> None:
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(devnull, sys.stdout.fileno())
        finally:
            os.close(devnull)
    except (OSError, ValueError, AttributeError):
        pass


def _is_broken_pipe(exc: OSError) -> bool:
    return isinstance(exc, BrokenPipeError) or exc.errno in (errno.EPIPE, errno.EINVAL)


def _write_stdout(text: str) -> bool:
    try:
        encoding = (getattr(sys.stdout, "encoding", None) or "").lower().replace("_", "-")
        if encoding in ("", "utf-8", "utf8"):
            sys.stdout.write(text)
            sys.stdout.flush()
            return True
        buffer = getattr(sys.stdout, "buffer", None)
        if buffer is not None:
            buffer.write(text.encode("utf-8"))
            buffer.flush()
            return True
        sys.stdout.write(text)
        sys.stdout.flush()
        return True
    except UnicodeEncodeError:
        buffer = getattr(sys.stdout, "buffer", None)
        if buffer is None:
            return False
        try:
            buffer.write(text.encode("utf-8"))
            buffer.flush()
            return True
        except OSError as exc:
            if _is_broken_pipe(exc):
                _silence_broken_pipe()
                return False
            raise
    except OSError as exc:
        if _is_broken_pipe(exc):
            _silence_broken_pipe()
            return False
        raise


def _port(value: str) -> int:
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("port must be an integer") from exc
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 0 and 65535")
    return port


def _validate_spacy_model(model_name: str) -> str:
    try:
        import spacy
    except ImportError as exc:
        raise RuntimeError(
            "spaCy is not installed. Install it with: pip install 'khmer-pii[english]'"
        ) from exc
    if not (spacy.util.is_package(model_name) or Path(model_name).exists()):
        raise RuntimeError(
            f"spaCy model {model_name!r} is not installed. Install it first or omit --spacy-model."
        )
    return model_name


def _warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def _build_runner(profile: str, spacy_model: str | None) -> Callable[[str], list]:
    """Return a callable that analyzes text under the given CLI profile."""
    from khmer_pii import BilingualAnalyzer, build_analyzer
    from khmer_pii.recognizers import resolve_overlaps

    def bounded(run: Callable[[str], list]) -> Callable[[str], list]:
        def checked(text: str) -> list:
            _check_text_length(text)
            return run(text)

        return checked

    if profile == "khmer":
        analyzer = build_analyzer("khmer")

        def run_khmer(text: str) -> list:
            return resolve_overlaps(list(analyzer.analyze(text=text, language="km")))

        return bounded(run_khmer)

    if profile == "english":
        if spacy_model:
            model_name = _validate_spacy_model(spacy_model)
            analyzer = build_analyzer("english", spacy_model=model_name)
        else:
            _warn(
                "no --spacy-model supplied; the English side runs model-free, "
                "so English PERSON recall is limited"
            )
            analyzer = build_analyzer("english")

        def run_english(text: str) -> list:
            return resolve_overlaps(list(analyzer.analyze(text=text, language="en")))

        return bounded(run_english)

    # bilingual
    english_analyzer = None
    if spacy_model:
        model_name = _validate_spacy_model(spacy_model)
        english_analyzer = build_analyzer("english", spacy_model=model_name)
    else:
        _warn(
            "no --spacy-model supplied; the English side runs model-free, "
            "so English PERSON recall is limited"
        )
    bilingual = BilingualAnalyzer(english_analyzer=english_analyzer)
    return bounded(lambda text: bilingual.analyze(text))


def _setup_error(exc: Exception) -> int:
    print(f"error: model or profile setup failed: {exc}", file=sys.stderr)
    return 2


def _detect(args: argparse.Namespace) -> int:
    path = Path(args.path)
    try:
        text = _read_utf8(path)
    except UnicodeDecodeError as exc:
        print(f"error: cannot read {path}: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"error: {_analysis_error(exc)}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: cannot read {path}: {exc}", file=sys.stderr)
        return 1
    try:
        runner = _build_runner(args.profile, args.spacy_model)
    except (RuntimeError, OSError, ImportError, ValueError) as exc:
        return _setup_error(exc)

    try:
        results = runner(text)
    except ValueError as exc:
        print(f"error: {_analysis_error(exc)}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - clean CLI error
        print(f"error: analysis failed: {exc}", file=sys.stderr)
        return 1
    lines = []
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
            lines.append(json.dumps(payload, ensure_ascii=False))
        else:
            lines.append(
                f"{payload['type']}\t{payload['start']}\t{payload['end']}\t"
                f"{payload['score']:.2f}\t{payload['value']}"
            )
    if lines:
        _write_stdout("\n".join(lines) + "\n")
    return 0


def _redact(args: argparse.Namespace) -> int:
    path = Path(args.path)
    try:
        text = _read_utf8(path)
    except UnicodeDecodeError as exc:
        print(f"error: cannot read {path}: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"error: {_analysis_error(exc)}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: cannot read {path}: {exc}", file=sys.stderr)
        return 1
    try:
        runner = _build_runner(args.profile, args.spacy_model)
    except (RuntimeError, OSError, ImportError, ValueError) as exc:
        return _setup_error(exc)

    try:
        operators = build_operators(args.style, placeholder=args.placeholder)
        results = runner(text)
        redacted = redact_results(text, results, operators)
    except ValueError as exc:
        print(f"error: {_analysis_error(exc)}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - clean CLI error
        print(f"error: redaction failed: {exc}", file=sys.stderr)
        return 1

    if args.out:
        out_path = Path(args.out)
        try:
            _write_out(out_path, redacted.text.encode("utf-8"))
        except OSError as exc:
            print(f"error: cannot write {out_path}: {exc}", file=sys.stderr)
            return 1
    else:
        _write_stdout(redacted.text)
    return 0


def _pseudonymize(args: argparse.Namespace) -> int:
    if args.out and _same_path(args.out, args.vault):
        print("error: --out must not be the same path as --vault", file=sys.stderr)
        return 2
    path = Path(args.path)
    try:
        text = _read_utf8(path)
    except UnicodeDecodeError as exc:
        print(f"error: cannot read {path}: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"error: {_analysis_error(exc)}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: cannot read {path}: {exc}", file=sys.stderr)
        return 1
    try:
        runner = _build_runner(args.profile, args.spacy_model)
    except (RuntimeError, OSError, ImportError, ValueError) as exc:
        return _setup_error(exc)

    vault_path = Path(args.vault)
    if vault_path.exists():
        try:
            vault = Pseudonymizer.load(vault_path)
        except (OSError, ValueError) as exc:
            print(f"error: cannot load vault {vault_path}: {exc}", file=sys.stderr)
            return 1
    else:
        vault = Pseudonymizer()

    try:
        results = runner(text)
        pseudonymized = vault.pseudonymize_results(text, results)
    except ValueError as exc:
        print(f"error: {_analysis_error(exc)}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - clean CLI error
        print(f"error: pseudonymization failed: {exc}", file=sys.stderr)
        return 1

    try:
        vault.save(vault_path)
    except (OSError, ValueError) as exc:
        print(f"error: cannot save vault {vault_path}: {exc}", file=sys.stderr)
        return 1

    if args.out:
        out_path = Path(args.out)
        try:
            _write_out(out_path, pseudonymized.text.encode("utf-8"))
        except OSError as exc:
            print(f"error: cannot write {out_path}: {exc}", file=sys.stderr)
            return 1
    else:
        _write_stdout(pseudonymized.text)
    return 0


def _rehydrate(args: argparse.Namespace) -> int:
    if args.out and _same_path(args.out, args.vault):
        print("error: --out must not be the same path as --vault", file=sys.stderr)
        return 2
    vault_path = Path(args.vault)
    try:
        vault = Pseudonymizer.load(vault_path)
    except (OSError, ValueError) as exc:
        print(f"error: cannot load vault {vault_path}: {exc}", file=sys.stderr)
        return 1

    path = Path(args.path)
    try:
        text = _read_utf8(path)
    except UnicodeDecodeError as exc:
        print(f"error: cannot read {path}: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"error: {_analysis_error(exc)}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: cannot read {path}: {exc}", file=sys.stderr)
        return 1

    try:
        restored = vault.rehydrate(text)
    except Exception as exc:  # noqa: BLE001 - clean CLI error
        print(f"error: rehydration failed: {exc}", file=sys.stderr)
        return 1

    if args.out:
        out_path = Path(args.out)
        try:
            _write_out(out_path, restored.encode("utf-8"))
        except OSError as exc:
            print(f"error: cannot write {out_path}: {exc}", file=sys.stderr)
            return 1
    else:
        _write_stdout(restored)
    return 0


def _demo(args: argparse.Namespace) -> int:
    return serve(port=args.port, open_browser=not args.no_browser)


def _eval(args: argparse.Namespace) -> int:
    try:
        runner = _build_runner(args.profile, args.spacy_model)
    except (RuntimeError, OSError, ImportError, ValueError) as exc:
        return _setup_error(exc)

    try:
        report = run_eval(args.fixtures_dir, runner, profile=args.profile)
    except FixtureError as exc:
        print(f"error: {_analysis_error(exc)}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"error: {_analysis_error(exc)}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - clean CLI error
        print(f"error: evaluation failed: {exc}", file=sys.stderr)
        return 1

    _write_stdout(render_table(report, profile=args.profile) + "\n")

    if args.out:
        out_path = Path(args.out)
        try:
            payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
            _write_out(out_path, payload.encode("utf-8"))
        except OSError as exc:
            print(f"error: cannot write {out_path}: {exc}", file=sys.stderr)
            return 1
        _write_stdout(f"\nWrote {out_path}\n")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="khmer-pii",
        description="Khmer PII detection, redaction, demo, and evaluation.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    detect = subparsers.add_parser("detect", help="detect PII in a single text file")
    detect.add_argument("path", help="path to a UTF-8 text file")
    detect.add_argument("--profile", choices=PROFILE_CHOICES, default="khmer")
    detect.add_argument("--spacy-model", default=None, help="English spaCy model name or path")
    detect.add_argument("--json", action="store_true", help="print one JSON object per result")
    detect.set_defaults(func=_detect)

    redact_parser = subparsers.add_parser("redact", help="detect and redact PII in a text file")
    redact_parser.add_argument("path", help="path to a UTF-8 text file")
    redact_parser.add_argument("--profile", choices=PROFILE_CHOICES, default="khmer")
    redact_parser.add_argument(
        "--spacy-model", default=None, help="English spaCy model name or path"
    )
    redact_parser.add_argument("--style", choices=STYLES, default="placeholder")
    redact_parser.add_argument(
        "--placeholder",
        default=None,
        help="replacement text for every entity (default: <ENTITY_TYPE>)",
    )
    redact_parser.add_argument("--out", default=None, help="write redacted text to this path")
    redact_parser.set_defaults(func=_redact)

    pseudonymize_parser = subparsers.add_parser(
        "pseudonymize", help="replace PII with tokens from a vault"
    )
    pseudonymize_parser.add_argument("path", help="path to a UTF-8 text file")
    pseudonymize_parser.add_argument(
        "--vault", required=True, help="path to the pseudonymization vault"
    )
    pseudonymize_parser.add_argument("--profile", choices=PROFILE_CHOICES, default="khmer")
    pseudonymize_parser.add_argument(
        "--spacy-model", default=None, help="English spaCy model name or path"
    )
    pseudonymize_parser.add_argument(
        "--out", default=None, help="write pseudonymized text to this path"
    )
    pseudonymize_parser.set_defaults(func=_pseudonymize)

    rehydrate_parser = subparsers.add_parser(
        "rehydrate", help="restore text from tokens in a vault"
    )
    rehydrate_parser.add_argument("path", help="path to a UTF-8 text file")
    rehydrate_parser.add_argument(
        "--vault", required=True, help="path to the pseudonymization vault"
    )
    rehydrate_parser.add_argument("--out", default=None, help="write restored text to this path")
    rehydrate_parser.set_defaults(func=_rehydrate)

    demo = subparsers.add_parser("demo", help="start the local browser demo")
    demo.add_argument(
        "--port", type=_port, default=8000, help="port on 127.0.0.1 from 0 to 65535 (default: 8000)"
    )
    demo.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    demo.set_defaults(func=_demo)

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
