from khmer_pii import RecognizerResult
from khmer_pii.analyzer import AnalyzerEngine, EntityRecognizer, RecognizerRegistry


class FixedRecognizer(EntityRecognizer):
    def __init__(
        self,
        supported_entities,
        supported_language="en",
        name=None,
        version="0.0.1",
        context=None,
        results=None,
    ):
        super().__init__(
            supported_entities=supported_entities,
            supported_language=supported_language,
            name=name,
            version=version,
            context=context,
        )
        self.results = results or []

    def analyze(self, text, entities, nlp_artifacts=None):
        if entities and not any(entity in self.supported_entities for entity in entities):
            return []
        return list(self.results)


def _result(entity_type="PERSON", start=0, end=4, score=0.8):
    return RecognizerResult(entity_type, start, end, score)


def test_entity_recognizer_defaults_and_methods():
    recognizer = FixedRecognizer(["PERSON"])
    assert recognizer.name == "FixedRecognizer"
    assert recognizer.version == "0.0.1"
    assert recognizer.supported_language == "en"
    assert recognizer.supported_entities == ["PERSON"]
    assert recognizer.context == []
    assert recognizer.get_supported_entities() == ["PERSON"]


def test_entity_recognizer_keyword_attributes():
    recognizer = FixedRecognizer(
        ["PERSON", "LOCATION"],
        supported_language="km",
        name="Custom",
        version="1.2.3",
        context=["name", "លោក"],
    )
    assert recognizer.name == "Custom"
    assert recognizer.version == "1.2.3"
    assert recognizer.supported_language == "km"
    assert recognizer.context == ["name", "លោក"]
    assert recognizer.get_supported_entities() == ["PERSON", "LOCATION"]


def test_entity_recognizer_analyze_is_abstract():
    try:
        EntityRecognizer(["PERSON"]).analyze("text", None)
    except NotImplementedError:
        pass
    else:  # pragma: no cover - failure path
        raise AssertionError("base analyze should raise NotImplementedError")


def test_registry_filters_by_language_and_entities():
    km_person = FixedRecognizer(["PERSON"], supported_language="km")
    en_person = FixedRecognizer(["PERSON"], supported_language="en")
    en_location = FixedRecognizer(["LOCATION"], supported_language="en")
    registry = RecognizerRegistry(
        recognizers=[km_person, en_person, en_location],
        supported_languages=["km", "en"],
    )
    assert registry.get_recognizers(language="km") == [km_person]
    assert registry.get_recognizers(language="en") == [en_person, en_location]
    assert registry.get_recognizers(language="en", entities=["PERSON"]) == [en_person]
    assert registry.get_recognizers(entities=["LOCATION"]) == [en_location]
    assert registry.get_recognizers(entities=["PERSON", "LOCATION"]) == [
        km_person,
        en_person,
        en_location,
    ]
    assert registry.get_recognizers(language="fr") == []


def test_registry_add_recognizer():
    registry = RecognizerRegistry()
    assert registry.get_recognizers() == []
    recognizer = FixedRecognizer(["PERSON"], supported_language="en")
    registry.add_recognizer(recognizer)
    assert registry.recognizers == [recognizer]
    assert registry.get_recognizers(language="en") == [recognizer]


def test_analyzer_concatenates_results_and_respects_filters():
    first = FixedRecognizer(
        ["PERSON"],
        supported_language="km",
        results=[_result("PERSON", 0, 4, 0.6)],
    )
    second = FixedRecognizer(
        ["PHONE_NUMBER"],
        supported_language="km",
        results=[_result("PHONE_NUMBER", 2, 8, 0.9)],
    )
    other_language = FixedRecognizer(
        ["PERSON"],
        supported_language="en",
        results=[_result("PERSON", 0, 4, 0.9)],
    )
    registry = RecognizerRegistry(
        recognizers=[first, second, other_language],
        supported_languages=["km", "en"],
    )
    analyzer = AnalyzerEngine(registry=registry, supported_languages=["km", "en"])

    results = analyzer.analyze(text="abcdefgh", language="km")
    assert [item.entity_type for item in results] == ["PERSON", "PHONE_NUMBER"]

    filtered = analyzer.analyze(text="abcdefgh", language="km", entities=["PERSON"])
    assert [item.entity_type for item in filtered] == ["PERSON"]


def test_analyzer_does_not_resolve_overlaps():
    first = FixedRecognizer(
        ["PERSON"],
        results=[_result("PERSON", 0, 6, 0.6)],
    )
    second = FixedRecognizer(
        ["ADDRESS"],
        results=[_result("ADDRESS", 3, 9, 0.5)],
    )
    registry = RecognizerRegistry(recognizers=[first, second], supported_languages=["en"])
    analyzer = AnalyzerEngine(registry=registry, supported_languages=["en"])
    results = analyzer.analyze(text="abcdefghi", language="en")
    assert len(results) == 2
    assert [(item.start, item.end) for item in results] == [(0, 6), (3, 9)]


def test_analyzer_unknown_language_returns_empty_list():
    recognizer = FixedRecognizer(["PERSON"], supported_language="en", results=[_result()])
    registry = RecognizerRegistry(recognizers=[recognizer], supported_languages=["en"])
    analyzer = AnalyzerEngine(registry=registry, supported_languages=["en"])
    assert analyzer.analyze(text="abcdef", language="fr") == []


def test_analyzer_defaults_to_empty_registry():
    analyzer = AnalyzerEngine()
    assert analyzer.registry.recognizers == []
    assert analyzer.analyze(text="text", language="en") == []
