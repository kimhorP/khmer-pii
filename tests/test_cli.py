import io
import json
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from khmer_pii.eval.cli import _write_stdout, main


def test_detect_json_smoke(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    path.write_text("ទូរសព្ទ 012 345 678", encoding="utf-8")
    assert main(["detect", str(path), "--profile", "khmer", "--json"]) == 0
    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    payloads = [json.loads(line) for line in lines]
    assert payloads
    phone = next(item for item in payloads if item["type"] == "PHONE_NUMBER")
    assert phone["value"] == "012 345 678"
    assert set(phone) == {"type", "start", "end", "value", "score", "recognizer", "language"}
    assert phone["language"] == "km"
    assert phone["recognizer"] == "KhmerPhoneRecognizer"


def test_detect_text_smoke(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    path.write_text("ទូរសព្ទ 012 345 678", encoding="utf-8")
    assert main(["detect", str(path)]) == 0
    out = capsys.readouterr().out
    assert "PHONE_NUMBER" in out
    assert "012 345 678" in out


def _make_fixtures(tmp_path):
    fixtures = tmp_path / "fixtures"
    (fixtures / "km").mkdir(parents=True)
    text = "ទូរសព្ទ 012 345 678"
    (fixtures / "km" / "a.txt").write_text(text, encoding="utf-8")
    start = text.index("012 345 678")
    gold = {
        "fixture": "km/a.txt",
        "type": "PHONE_NUMBER",
        "start": start,
        "end": start + len("012 345 678"),
        "value": "012 345 678",
    }
    (fixtures / "gold.jsonl").write_text(
        json.dumps(gold, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return fixtures


def test_eval_cli_writes_report_and_table(tmp_path, capsys):
    fixtures = _make_fixtures(tmp_path)
    out_path = tmp_path / "reports" / "khmer.json"
    assert main(["eval", str(fixtures), "--profile", "khmer", "--out", str(out_path)]) == 0
    out = capsys.readouterr().out
    assert "## khmer" in out
    assert "| Entity |" in out
    assert out_path.is_file()
    report = json.loads(out_path.read_text(encoding="utf-8"))
    assert report["profile"] == "khmer"
    assert report["per_type"]["PHONE_NUMBER"]["tp"] == 1
    assert report["missed_gold"] == []


def test_eval_cli_does_not_fail_on_low_recall(tmp_path, capsys):
    fixtures = _make_fixtures(tmp_path)
    gold_path = fixtures / "gold.jsonl"
    record = json.loads(gold_path.read_text(encoding="utf-8").strip())
    record.update({"type": "KH_PASSPORT", "value": "012 345 678"})
    gold_path.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")
    assert main(["eval", str(fixtures), "--profile", "khmer"]) == 0
    out = capsys.readouterr().out
    assert "missed: 1" in out


def test_cli_missing_spacy_model_is_clear_error(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    path.write_text("hello", encoding="utf-8")
    code = main(
        ["detect", str(path), "--profile", "bilingual", "--spacy-model", "not_a_real_model_xyz"]
    )
    assert code == 2
    assert "not installed" in capsys.readouterr().err


def test_cli_missing_spacy_package_exits_2(tmp_path, capsys, monkeypatch):
    path = tmp_path / "doc.txt"
    path.write_text("hello", encoding="utf-8")
    monkeypatch.setitem(sys.modules, "spacy", None)
    code = main(["detect", str(path), "--profile", "english", "--spacy-model", "en_core_web_sm"])
    assert code == 2
    err = capsys.readouterr().err
    assert "spaCy" in err
    assert "not installed" in err
    assert "pip install 'khmer-pii[english]'" in err
    assert "Traceback" not in err


def test_cli_bilingual_without_model_warns(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    path.write_text("Dara Sok និង លោក សុខ ដារា", encoding="utf-8")
    assert main(["detect", str(path), "--profile", "bilingual", "--json"]) == 0
    captured = capsys.readouterr()
    assert "English PERSON recall is limited" in captured.err
    assert "សុខ ដារា" in captured.out


def test_cli_invalid_fixtures_exit_nonzero(tmp_path, capsys):
    fixtures = tmp_path / "fixtures"
    (fixtures / "km").mkdir(parents=True)
    (fixtures / "km" / "a.txt").write_text("hello", encoding="utf-8")
    (fixtures / "gold.jsonl").write_text("{bad json\n", encoding="utf-8")
    assert main(["eval", str(fixtures)]) == 1
    assert "invalid JSON" in capsys.readouterr().err


def test_cli_missing_input_file(tmp_path, capsys):
    assert main(["detect", str(tmp_path / "missing.txt")]) == 1
    assert "cannot read" in capsys.readouterr().err


def test_redact_cli_stdout_is_exact(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    text = "លោក សុខ ដារា ទូរសព្ទ 012 345 678\n"
    path.write_text(text, encoding="utf-8")
    assert main(["redact", str(path)]) == 0
    captured = capsys.readouterr()
    assert captured.out == "លោក <PERSON> ទូរសព្ទ <PHONE_NUMBER>\n"
    assert captured.err == ""


def test_redact_cli_preserves_non_pii_text_byte_for_byte(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    text = "សួស្តី\u200bពិភពលោក\n\nថ្ងៃនេះអាកាសធាតុល្អ។  \n"
    path.write_text(text, encoding="utf-8")
    assert main(["redact", str(path)]) == 0
    assert capsys.readouterr().out == text


def test_redact_cli_styles(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    text = "លោក សុខ ដារា ទូរសព្ទ 012 345 678"
    path.write_text(text, encoding="utf-8")
    cases = [
        (["--style", "placeholder"], "លោក <PERSON> ទូរសព្ទ <PHONE_NUMBER>"),
        (
            ["--style", "placeholder", "--placeholder", "[PII]"],
            "លោក [PII] ទូរសព្ទ [PII]",
        ),
        (["--style", "redact"], "លោក  ទូរសព្ទ "),
        (["--style", "mask"], "លោក ******** ទូរសព្ទ ***********"),
    ]
    for extra, expected in cases:
        assert main(["redact", str(path), *extra]) == 0
        assert capsys.readouterr().out == expected


def test_redact_cli_writes_out_file(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    path.write_text("ទូរសព្ទ 012 345 678\n", encoding="utf-8")
    out_path = tmp_path / "reports" / "redacted.txt"
    assert main(["redact", str(path), "--out", str(out_path)]) == 0
    assert capsys.readouterr().out == ""
    assert out_path.read_text(encoding="utf-8") == "ទូរសព្ទ <PHONE_NUMBER>\n"


def test_redact_cli_english_profile(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    path.write_text("Passport: P1234567", encoding="utf-8")
    assert main(["redact", str(path), "--profile", "english"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "Passport: <KH_PASSPORT>"
    assert "English PERSON recall is limited" in captured.err


def test_redact_cli_missing_spacy_model_exit_2(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    path.write_text("hello", encoding="utf-8")
    code = main(
        ["redact", str(path), "--profile", "bilingual", "--spacy-model", "not_a_real_model_xyz"]
    )
    assert code == 2
    assert "not installed" in capsys.readouterr().err


def test_redact_cli_missing_input_file(tmp_path, capsys):
    assert main(["redact", str(tmp_path / "missing.txt")]) == 1
    assert "cannot read" in capsys.readouterr().err


def test_redact_cli_invalid_profile(tmp_path):
    path = tmp_path / "doc.txt"
    path.write_text("hello", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        main(["redact", str(path), "--profile", "french"])
    assert exc.value.code == 2


def test_demo_cli_passes_options(monkeypatch):
    calls = []

    def fake_serve(port=8000, open_browser=True):
        calls.append((port, open_browser))
        return 0

    monkeypatch.setattr("khmer_pii.eval.cli.serve", fake_serve)
    assert main(["demo", "--port", "8765", "--no-browser"]) == 0
    assert calls == [(8765, False)]
    assert main(["demo"]) == 0
    assert calls == [(8765, False), (8000, True)]


@pytest.mark.parametrize("port", ["-1", "65536", "70000", "not-a-port"])
def test_demo_cli_rejects_invalid_port(port, capsys):
    with pytest.raises(SystemExit) as exc:
        main(["demo", "--port", port])
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "Traceback" not in err
    assert "between 0 and 65535" in err or "must be an integer" in err


def test_detect_cli_preserves_crlf_and_lone_cr_offsets(tmp_path, capsys):
    for newline in ("\r\n", "\r"):
        text = f"សួស្តី{newline}ទូរសព្ទ 012 345 678{newline}បញ្ចប់{newline}"
        path = tmp_path / "doc.txt"
        path.write_bytes(text.encode("utf-8"))
        assert main(["detect", str(path), "--json"]) == 0
        payloads = [
            json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()
        ]
        phone = next(item for item in payloads if item["type"] == "PHONE_NUMBER")
        start = text.index("012 345 678")
        assert phone["start"] == start
        assert phone["end"] == start + len("012 345 678")
        assert phone["value"] == "012 345 678"


def test_redact_cli_preserves_crlf_and_lone_cr_bytes(tmp_path, capsys):
    for newline in ("\r\n", "\r"):
        text = f"សួស្តី{newline}ទូរសព្ទ 012 345 678{newline}បញ្ចប់{newline}"
        expected = f"សួស្តី{newline}ទូរសព្ទ <PHONE_NUMBER>{newline}បញ្ចប់{newline}"
        path = tmp_path / "doc.txt"
        path.write_bytes(text.encode("utf-8"))
        assert main(["redact", str(path)]) == 0
        assert capsys.readouterr().out == expected

        out_path = tmp_path / "out.txt"
        assert main(["redact", str(path), "--out", str(out_path)]) == 0
        assert out_path.read_bytes() == expected.encode("utf-8")


@pytest.mark.parametrize("command", ["detect", "redact"])
def test_cli_invalid_utf8_is_clean_read_error(tmp_path, capsys, command):
    path = tmp_path / "bad.txt"
    path.write_bytes(b"\xff\xfe\x00")
    assert main([command, str(path)]) == 1
    captured = capsys.readouterr()
    assert "cannot read" in captured.err
    assert "Traceback" not in captured.err


def test_redact_cli_reports_too_long_text_cleanly(tmp_path, capsys, monkeypatch):
    path = tmp_path / "doc.txt"
    path.write_text("hello", encoding="utf-8")

    def fail_runner(text):
        raise ValueError("[E088] Text of length 99 exceeds maximum of 10.")

    monkeypatch.setattr("khmer_pii.eval.cli._build_runner", lambda profile, model: fail_runner)
    assert main(["redact", str(path)]) == 1
    err = capsys.readouterr().err
    assert "text is too long for the analyzer" in err
    assert "E088" not in err
    assert "Traceback" not in err


@pytest.mark.parametrize("command", ["detect", "redact", "rehydrate"])
def test_cli_rejects_over_limit_input_text_cleanly(tmp_path, capsys, monkeypatch, command):
    monkeypatch.setattr("khmer_pii.eval.cli.MAX_TEXT_LENGTH", 5)
    path = tmp_path / "doc.txt"
    path.write_text("123456", encoding="utf-8")
    argv = [command, str(path)]
    if command == "rehydrate":
        vault_path = tmp_path / "vault.json"
        vault_path.write_text(
            json.dumps({"version": 1, "tokens": {}}),
            encoding="utf-8",
        )
        argv += ["--vault", str(vault_path)]
    assert main(argv) == 1
    err = capsys.readouterr().err
    assert "text is too long for the analyzer" in err
    assert "Traceback" not in err


def test_pseudonymize_cli_rejects_over_limit_input_cleanly(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr("khmer_pii.eval.cli.MAX_TEXT_LENGTH", 5)
    path = tmp_path / "doc.txt"
    path.write_text("123456", encoding="utf-8")
    vault_path = tmp_path / "vault.json"
    assert main(["pseudonymize", str(path), "--vault", str(vault_path)]) == 1
    err = capsys.readouterr().err
    assert "text is too long for the analyzer" in err
    assert "Traceback" not in err
    assert not vault_path.exists()


def test_cli_rejects_oversized_input_file_before_reading(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr("khmer_pii.eval.cli.MAX_TEXT_LENGTH", 1)
    path = tmp_path / "doc.txt"
    path.write_bytes(b"12345")
    real_read_bytes = Path.read_bytes
    read_calls = []

    def guarded_read_bytes(self):
        if self == path:
            read_calls.append(self)
            raise AssertionError("oversized input should not be read")
        return real_read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", guarded_read_bytes)
    assert main(["detect", str(path)]) == 1
    err = capsys.readouterr().err
    assert "text is too long for the analyzer" in err
    assert "Traceback" not in err
    assert read_calls == []


def test_eval_cli_rejects_over_limit_fixture_cleanly(tmp_path, capsys, monkeypatch):
    fixtures = _make_fixtures(tmp_path)
    monkeypatch.setattr("khmer_pii.profiles.MAX_TEXT_LENGTH", 5)
    assert main(["eval", str(fixtures)]) == 1
    err = capsys.readouterr().err
    assert "text is too long for the analyzer" in err
    assert "Traceback" not in err


def test_redact_cli_out_file_is_0600_and_overwrites_0644(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    path.write_text("ទូរសព្ទ 012 345 678\n", encoding="utf-8")
    out_path = tmp_path / "reports" / "redacted.txt"
    out_path.parent.mkdir()
    out_path.write_text("old content", encoding="utf-8")
    out_path.chmod(0o644)
    assert main(["redact", str(path), "--out", str(out_path)]) == 0
    assert stat.S_IMODE(out_path.stat().st_mode) == 0o600
    assert out_path.read_text(encoding="utf-8") == "ទូរសព្ទ <PHONE_NUMBER>\n"


def test_pseudonymize_and_rehydrate_cli_out_files_are_0600(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    text = "លោក សុខ ដារា ទូរសព្ទ 012 345 678\n"
    path.write_text(text, encoding="utf-8")
    vault_path = tmp_path / "vault.json"
    out_path = tmp_path / "out.txt"
    assert (
        main(["pseudonymize", str(path), "--vault", str(vault_path), "--out", str(out_path)]) == 0
    )
    assert stat.S_IMODE(out_path.stat().st_mode) == 0o600

    restored_path = tmp_path / "restored.txt"
    restored_path.write_text("old content", encoding="utf-8")
    restored_path.chmod(0o644)
    assert (
        main(
            [
                "rehydrate",
                str(out_path),
                "--vault",
                str(vault_path),
                "--out",
                str(restored_path),
            ]
        )
        == 0
    )
    assert stat.S_IMODE(restored_path.stat().st_mode) == 0o600
    assert restored_path.read_text(encoding="utf-8") == text


def test_eval_cli_out_file_is_0600(tmp_path, capsys):
    fixtures = _make_fixtures(tmp_path)
    out_path = tmp_path / "reports" / "report.json"
    assert main(["eval", str(fixtures), "--out", str(out_path)]) == 0
    assert stat.S_IMODE(out_path.stat().st_mode) == 0o600


def test_pseudonymize_cli_rejects_out_equal_to_vault(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    path.write_text("លោក សុខ ដារា", encoding="utf-8")
    vault_path = tmp_path / "vault.json"
    original = '{"version": 1, "tokens": {}}\n'
    vault_path.write_text(original, encoding="utf-8")
    code = main(
        [
            "pseudonymize",
            str(path),
            "--vault",
            str(vault_path),
            "--out",
            str(vault_path),
        ]
    )
    assert code == 2
    err = capsys.readouterr().err
    assert "--out" in err
    assert "vault" in err
    assert "Traceback" not in err
    assert vault_path.read_text(encoding="utf-8") == original


def test_pseudonymize_cli_rejects_out_resolving_to_vault(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    path.write_text("លោក សុខ ដារា", encoding="utf-8")
    vault_path = tmp_path / "vault.json"
    original = '{"version": 1, "tokens": {}}\n'
    vault_path.write_text(original, encoding="utf-8")
    link_path = tmp_path / "vault-link.json"
    link_path.symlink_to(vault_path)
    code = main(
        [
            "pseudonymize",
            str(path),
            "--vault",
            str(vault_path),
            "--out",
            str(link_path),
        ]
    )
    assert code == 2
    capsys.readouterr()
    assert vault_path.read_text(encoding="utf-8") == original


def test_rehydrate_cli_rejects_out_equal_to_vault(tmp_path, capsys):
    payload = {
        "version": 1,
        "tokens": {"<PERSON_aaaaaaaa>": {"entity_type": "PERSON", "value": "សុខ ដារា"}},
    }
    vault_path = tmp_path / "vault.json"
    original = json.dumps(payload, ensure_ascii=False)
    vault_path.write_text(original, encoding="utf-8")
    path = tmp_path / "doc.txt"
    path.write_text("លោក <PERSON_aaaaaaaa>", encoding="utf-8")
    code = main(["rehydrate", str(path), "--vault", str(vault_path), "--out", str(vault_path)])
    assert code == 2
    err = capsys.readouterr().err
    assert "--out" in err
    assert "vault" in err
    assert "Traceback" not in err
    assert vault_path.read_text(encoding="utf-8") == original


def test_redact_cli_wraps_unexpected_redaction_error(tmp_path, capsys, monkeypatch):
    path = tmp_path / "doc.txt"
    path.write_text("hello", encoding="utf-8")

    def fail_redact(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr("khmer_pii.eval.cli.redact_results", fail_redact)
    assert main(["redact", str(path)]) == 1
    err = capsys.readouterr().err
    assert "redaction failed: boom" in err
    assert "Traceback" not in err


def test_write_stdout_falls_back_to_utf8_bytes_for_non_utf8_stream(monkeypatch):
    class FakeStdout:
        encoding = "ascii"
        buffer = io.BytesIO()

        def write(self, text):
            raise AssertionError("text write should not be used")

        def flush(self):
            pass

    fake = FakeStdout()
    monkeypatch.setattr("khmer_pii.eval.cli.sys.stdout", fake)
    _write_stdout("សួស្តី")
    assert fake.buffer.getvalue() == "សួស្តី".encode()


def test_detect_cli_handles_broken_pipe_cleanly(tmp_path, monkeypatch):
    path = tmp_path / "doc.txt"
    path.write_text("ទូរសព្ទ 012 345 678", encoding="utf-8")

    class BrokenStdout:
        encoding = "utf-8"

        def write(self, text):
            raise BrokenPipeError("closed")

        def flush(self):
            pass

        def fileno(self):
            raise OSError("no fileno")

        def isatty(self):
            return False

    monkeypatch.setattr("khmer_pii.eval.cli.sys.stdout", BrokenStdout())
    assert main(["detect", str(path)]) == 0


def test_cli_invalid_existing_spacy_model_path_exits_2(tmp_path, capsys):
    model_dir = tmp_path / "not_a_model"
    model_dir.mkdir()
    doc = tmp_path / "doc.txt"
    doc.write_text("hello 012345678", encoding="utf-8")
    fixtures = _make_fixtures(tmp_path)
    commands = [
        ["detect", str(doc), "--profile", "english", "--spacy-model", str(model_dir)],
        ["redact", str(doc), "--profile", "english", "--spacy-model", str(model_dir)],
        ["eval", str(fixtures), "--profile", "english", "--spacy-model", str(model_dir)],
    ]
    for argv in commands:
        assert main(argv) == 2
        captured = capsys.readouterr()
        assert "error" in captured.err
        assert "Traceback" not in captured.err


def test_eval_cli_invalid_utf8_fixture_and_gold_are_clean_errors(tmp_path, capsys):
    fixtures = tmp_path / "fixtures"
    (fixtures / "km").mkdir(parents=True)
    (fixtures / "km" / "a.txt").write_bytes(b"\xff\xfe")
    (fixtures / "gold.jsonl").write_text("", encoding="utf-8")
    assert main(["eval", str(fixtures)]) == 1
    err = capsys.readouterr().err
    assert "cannot read" in err
    assert "Traceback" not in err

    (fixtures / "km" / "a.txt").write_text("hello", encoding="utf-8")
    (fixtures / "gold.jsonl").write_bytes(b"\xff\xfe")
    assert main(["eval", str(fixtures)]) == 1
    err = capsys.readouterr().err
    assert "cannot read" in err
    assert "Traceback" not in err


def test_eval_cli_out_directory_error_is_clean(tmp_path, capsys):
    fixtures = _make_fixtures(tmp_path)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    assert main(["eval", str(fixtures), "--out", str(out_dir)]) == 1
    err = capsys.readouterr().err
    assert "cannot write" in err
    assert "Traceback" not in err


def test_khmer_detect_cli_never_imports_spacy(tmp_path):
    path = tmp_path / "doc.txt"
    path.write_text("ទូរសព្ទ 012 345 678", encoding="utf-8")
    code = (
        "import sys\n"
        "from khmer_pii.eval.cli import main\n"
        f"assert main(['detect', {str(path)!r}, '--profile', 'khmer']) == 0\n"
        "assert 'spacy' not in sys.modules, 'spacy imported for khmer detect'\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr


def test_eval_cli_reports_analyzer_value_error_cleanly(tmp_path, capsys, monkeypatch):
    fixtures = _make_fixtures(tmp_path)

    def fail(*args, **kwargs):
        raise ValueError("[E088] Text of length 99 exceeds maximum of 10.")

    monkeypatch.setattr("khmer_pii.eval.cli.run_eval", fail)
    assert main(["eval", str(fixtures)]) == 1
    err = capsys.readouterr().err
    assert "text is too long for the analyzer" in err
    assert "E088" not in err
    assert "Traceback" not in err


def test_pseudonymize_cli_creates_fresh_0600_vault_and_outputs_tokens(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    text = "លោក សុខ ដារា ទូរសព្ទ 012 345 678\n"
    path.write_text(text, encoding="utf-8")
    vault_path = tmp_path / "vault.json"
    out_path = tmp_path / "out.txt"

    assert (
        main(["pseudonymize", str(path), "--vault", str(vault_path), "--out", str(out_path)]) == 0
    )
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""
    assert stat.S_IMODE(vault_path.stat().st_mode) == 0o600

    out = out_path.read_text(encoding="utf-8")
    assert out != text
    assert "សុខ ដារា" not in out
    assert "012 345 678" not in out
    assert "<PERSON_" in out
    assert "<PHONE_NUMBER_" in out

    payload = json.loads(vault_path.read_text(encoding="utf-8"))
    assert payload["version"] == 1
    assert len(payload["tokens"]) == 2


def test_rehydrate_cli_restores_exact_original_text(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    text = "លោក សុខ ដារា ទូរសព្ទ 012 345 678\n"
    path.write_bytes(text.encode("utf-8"))
    vault_path = tmp_path / "vault.json"
    out_path = tmp_path / "out.txt"
    assert (
        main(["pseudonymize", str(path), "--vault", str(vault_path), "--out", str(out_path)]) == 0
    )

    restored_path = tmp_path / "restored.txt"
    assert (
        main(["rehydrate", str(out_path), "--vault", str(vault_path), "--out", str(restored_path)])
        == 0
    )
    assert restored_path.read_bytes() == text.encode("utf-8")

    assert main(["rehydrate", str(out_path), "--vault", str(vault_path)]) == 0
    assert capsys.readouterr().out == text


def test_pseudonymize_cli_reuses_tokens_and_extends_vault(tmp_path, capsys):
    vault_path = tmp_path / "vault.json"
    first_path = tmp_path / "first.txt"
    first_path.write_text("លោក សុខ ដារា\n", encoding="utf-8")
    assert main(["pseudonymize", str(first_path), "--vault", str(vault_path)]) == 0
    first = capsys.readouterr().out

    second_path = tmp_path / "second.txt"
    second_path.write_text("លោក សុខ ដារា ទូរសព្ទ 012 345 678\n", encoding="utf-8")
    assert main(["pseudonymize", str(second_path), "--vault", str(vault_path)]) == 0
    second = capsys.readouterr().out

    payload = json.loads(vault_path.read_text(encoding="utf-8"))
    person_tokens = [
        token for token, entry in payload["tokens"].items() if entry["entity_type"] == "PERSON"
    ]
    phone_tokens = [
        token
        for token, entry in payload["tokens"].items()
        if entry["entity_type"] == "PHONE_NUMBER"
    ]
    assert len(person_tokens) == 1
    assert person_tokens[0] in first
    assert person_tokens[0] in second
    assert len(phone_tokens) == 1
    assert phone_tokens[0] in second
    assert "012 345 678" not in second
    assert stat.S_IMODE(vault_path.stat().st_mode) == 0o600


def test_rehydrate_cli_missing_vault_is_clean_error(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    path.write_text("hello", encoding="utf-8")
    code = main(["rehydrate", str(path), "--vault", str(tmp_path / "missing.json")])
    assert code == 1
    err = capsys.readouterr().err
    assert "vault" in err
    assert "Traceback" not in err


def test_rehydrate_cli_malformed_vault_is_clean_error(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    path.write_text("hello", encoding="utf-8")
    vault_path = tmp_path / "vault.json"
    vault_path.write_text("{bad json", encoding="utf-8")
    code = main(["rehydrate", str(path), "--vault", str(vault_path)])
    assert code == 1
    err = capsys.readouterr().err
    assert "vault" in err
    assert "Traceback" not in err


def test_pseudonymize_cli_malformed_vault_is_clean_error(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    path.write_text("លោក សុខ ដារា", encoding="utf-8")
    vault_path = tmp_path / "vault.json"
    vault_path.write_text("{bad json", encoding="utf-8")
    code = main(["pseudonymize", str(path), "--vault", str(vault_path)])
    assert code == 1
    captured = capsys.readouterr()
    assert "vault" in captured.err
    assert "Traceback" not in captured.err
    assert captured.out == ""
    assert vault_path.read_text(encoding="utf-8") == "{bad json"


def test_pseudonymize_cli_invalid_profile_exits_2(tmp_path):
    path = tmp_path / "doc.txt"
    path.write_text("hello", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        main(
            [
                "pseudonymize",
                str(path),
                "--vault",
                str(tmp_path / "vault.json"),
                "--profile",
                "french",
            ]
        )
    assert exc.value.code == 2


@pytest.mark.parametrize("profile", ["english", "bilingual"])
def test_pseudonymize_cli_missing_spacy_model_exits_2(tmp_path, capsys, profile):
    path = tmp_path / "doc.txt"
    path.write_text("hello", encoding="utf-8")
    vault_path = tmp_path / "vault.json"
    code = main(
        [
            "pseudonymize",
            str(path),
            "--vault",
            str(vault_path),
            "--profile",
            profile,
            "--spacy-model",
            "not_a_real_model_xyz",
        ]
    )
    assert code == 2
    err = capsys.readouterr().err
    assert "not installed" in err
    assert "Traceback" not in err
    assert not vault_path.exists()


def test_pseudonymize_cli_preserves_crlf_lone_cr_and_non_pii(tmp_path, capsys):
    for newline in ("\r\n", "\r"):
        text = f"សួស្តី{newline}ទូរសព្ទ 012 345 678{newline}បញ្ចប់{newline}"
        path = tmp_path / "doc.txt"
        path.write_bytes(text.encode("utf-8"))
        vault_path = tmp_path / f"vault-{len(newline)}.json"
        out_path = tmp_path / "out.txt"

        assert (
            main(["pseudonymize", str(path), "--vault", str(vault_path), "--out", str(out_path)])
            == 0
        )
        data = out_path.read_bytes().decode("utf-8")
        assert data.startswith(f"សួស្តី{newline}ទូរសព្ទ <PHONE_NUMBER_")
        assert data.endswith(f"{newline}បញ្ចប់{newline}")
        assert "012 345 678" not in data
        assert "\n" in data or "\r" in data

        restored_path = tmp_path / "restored.txt"
        assert (
            main(
                [
                    "rehydrate",
                    str(out_path),
                    "--vault",
                    str(vault_path),
                    "--out",
                    str(restored_path),
                ]
            )
            == 0
        )
        assert restored_path.read_bytes() == text.encode("utf-8")

        assert main(["pseudonymize", str(path), "--vault", str(vault_path)]) == 0
        stdout_data = capsys.readouterr().out
        assert stdout_data.startswith(f"សួស្តី{newline}ទូរសព្ទ <PHONE_NUMBER_")
        assert stdout_data.endswith(f"{newline}បញ្ចប់{newline}")


def test_pseudonymize_cli_preserves_non_pii_text_byte_for_byte(tmp_path, capsys):
    text = "សួស្តី\u200bពិភពលោក\n\nថ្ងៃនេះអាកាសធាតុល្អ។  \n"
    path = tmp_path / "doc.txt"
    path.write_bytes(text.encode("utf-8"))
    vault_path = tmp_path / "vault.json"
    assert main(["pseudonymize", str(path), "--vault", str(vault_path)]) == 0
    assert capsys.readouterr().out == text
    assert stat.S_IMODE(vault_path.stat().st_mode) == 0o600


def test_pseudonymize_cli_save_failure_writes_no_output(tmp_path, capsys):
    path = tmp_path / "doc.txt"
    path.write_text("លោក សុខ ដារា", encoding="utf-8")
    out_path = tmp_path / "out.txt"
    vault_path = tmp_path / "missing" / "vault.json"

    code = main(["pseudonymize", str(path), "--vault", str(vault_path), "--out", str(out_path)])
    assert code == 1
    captured = capsys.readouterr()
    assert "cannot save vault" in captured.err
    assert "Traceback" not in captured.err
    assert captured.out == ""
    assert not out_path.exists()


def test_redact_cli_has_no_vault_option_or_file(tmp_path, capsys):
    doc = tmp_path / "doc.txt"
    doc.write_text("ទូរសព្ទ 012 345 678", encoding="utf-8")
    vault_path = tmp_path / "vault.json"

    with pytest.raises(SystemExit) as exc:
        main(["redact", str(doc), "--vault", str(vault_path)])
    assert exc.value.code == 2
    capsys.readouterr()
    assert not vault_path.exists()

    assert main(["redact", str(doc)]) == 0
    capsys.readouterr()
    assert sorted(item.name for item in tmp_path.iterdir()) == ["doc.txt"]


def test_rehydrate_cli_does_not_build_an_analyzer(tmp_path, capsys, monkeypatch):
    payload = {
        "version": 1,
        "tokens": {"<PERSON_aaaaaaaa>": {"entity_type": "PERSON", "value": "សុខ ដារា"}},
    }
    vault_path = tmp_path / "vault.json"
    vault_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    path = tmp_path / "doc.txt"
    path.write_text("លោក <PERSON_aaaaaaaa>", encoding="utf-8")

    def fail(*args, **kwargs):
        raise AssertionError("analyzer should not be built for rehydrate")

    monkeypatch.setattr("khmer_pii.eval.cli._build_runner", fail)
    monkeypatch.setattr("khmer_pii.pseudonym.analyze", fail)
    assert main(["rehydrate", str(path), "--vault", str(vault_path)]) == 0
    assert capsys.readouterr().out == "លោក សុខ ដារា"


def test_rehydrate_cli_never_imports_spacy(tmp_path):
    payload = {
        "version": 1,
        "tokens": {"<PERSON_aaaaaaaa>": {"entity_type": "PERSON", "value": "សុខ ដារា"}},
    }
    vault_path = tmp_path / "vault.json"
    vault_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    path = tmp_path / "doc.txt"
    path.write_text("<PERSON_aaaaaaaa>", encoding="utf-8")
    code = (
        "import sys\n"
        "from khmer_pii.eval.cli import main\n"
        f"assert main(['rehydrate', {str(path)!r}, '--vault', {str(vault_path)!r}]) == 0\n"
        "assert 'spacy' not in sys.modules, 'spacy imported for rehydrate'\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
