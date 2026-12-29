import subprocess
import sys
import types
from types import SimpleNamespace

import pytest

from khmer_pii.recognizers.spacy_ner import SpacyNerRecognizer


def _fake_spacy(entities, calls=None):
    module = types.ModuleType("spacy")

    def load(model):
        if calls is not None:
            calls.append(model)

        def nlp(text):
            return SimpleNamespace(
                ents=[
                    SimpleNamespace(label_=label, start_char=start, end_char=end)
                    for label, start, end in entities
                ]
            )

        return nlp

    module.load = load
    return module


def test_spacy_ner_attributes(monkeypatch):
    monkeypatch.setitem(sys.modules, "spacy", _fake_spacy([]))
    recognizer = SpacyNerRecognizer(model="fake_model")
    assert recognizer.name == "SpacyNerRecognizer"
    assert recognizer.supported_language == "en"
    assert recognizer.ner_strength == 0.85
    assert recognizer.get_supported_entities() == [
        "PERSON",
        "LOCATION",
        "ORGANIZATION",
        "DATE_TIME",
        "NRP",
    ]


def test_spacy_ner_maps_labels_and_drops_unknown(monkeypatch):
    calls = []
    entities = [
        ("PER", 0, 3),
        ("PERSON", 4, 7),
        ("LOC", 8, 11),
        ("LOCATION", 12, 15),
        ("GPE", 16, 19),
        ("FAC", 20, 23),
        ("ORG", 24, 27),
        ("DATE", 28, 31),
        ("TIME", 32, 35),
        ("NORP", 36, 39),
        ("MONEY", 40, 44),
        ("CARDINAL", 45, 48),
    ]
    monkeypatch.setitem(sys.modules, "spacy", _fake_spacy(entities, calls))
    recognizer = SpacyNerRecognizer(model="fake_model")
    results = recognizer.analyze("x" * 50, None)
    assert calls == ["fake_model"]
    assert [(result.entity_type, result.start, result.end) for result in results] == [
        ("PERSON", 0, 3),
        ("PERSON", 4, 7),
        ("LOCATION", 8, 11),
        ("LOCATION", 12, 15),
        ("LOCATION", 16, 19),
        ("LOCATION", 20, 23),
        ("ORGANIZATION", 24, 27),
        ("DATE_TIME", 28, 31),
        ("DATE_TIME", 32, 35),
        ("NRP", 36, 39),
    ]
    for result in results:
        assert result.score == 0.85
        assert result.analysis_explanation is not None
        assert result.analysis_explanation.recognizer == "SpacyNerRecognizer"
        assert result.recognition_metadata["recognizer_name"] == "SpacyNerRecognizer"
        assert result.recognition_metadata["language"] == "en"


def test_spacy_ner_respects_entities_filter(monkeypatch):
    entities = [
        ("PER", 0, 3),
        ("ORG", 4, 7),
        ("MONEY", 8, 10),
    ]
    monkeypatch.setitem(sys.modules, "spacy", _fake_spacy(entities))
    recognizer = SpacyNerRecognizer(model="fake_model")
    results = recognizer.analyze("x" * 12, ["PERSON"])
    assert [(result.entity_type, result.start, result.end) for result in results] == [
        ("PERSON", 0, 3)
    ]
    assert recognizer.analyze("x" * 12, ["PHONE_NUMBER"]) == []
    assert recognizer.analyze("", ["PERSON"]) == []


def test_spacy_ner_missing_spacy_raises_install_hint(monkeypatch):
    monkeypatch.setitem(sys.modules, "spacy", None)
    with pytest.raises(RuntimeError, match=r"pip install 'khmer-pii\[english\]'"):
        SpacyNerRecognizer(model="fake_model")


def test_spacy_ner_missing_model_raises_download_hint():
    module = types.ModuleType("spacy")

    def load(model):
        raise OSError("can't find model 'missing_model'")

    module.load = load
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setitem(sys.modules, "spacy", module)
    try:
        with pytest.raises(RuntimeError, match="missing_model") as excinfo:
            SpacyNerRecognizer(model="missing_model")
        message = str(excinfo.value)
        assert "python -m spacy download missing_model" in message
        assert "path" in message
    finally:
        monkeypatch.undo()


def test_import_khmer_pii_and_cli_do_not_import_spacy():
    code = (
        "import sys\n"
        "import khmer_pii\n"
        "assert 'spacy' not in sys.modules, 'spacy imported by khmer_pii'\n"
        "import khmer_pii.eval.cli\n"
        "assert 'spacy' not in sys.modules, 'spacy imported by khmer_pii.eval.cli'\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
