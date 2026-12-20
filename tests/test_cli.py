import json

from khmer_pii.eval.cli import main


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
