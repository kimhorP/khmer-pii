import pytest

from khmer_pii import (
    AnalysisExplanation,
    EngineResult,
    OperatorConfig,
    OperatorResult,
    RecognizerResult,
)
from khmer_pii.results import VALID_OPERATOR_NAMES


def test_recognizer_result_positional_and_defaults():
    result = RecognizerResult("PERSON", 1, 4, 0.75)
    assert result.entity_type == "PERSON"
    assert result.start == 1
    assert result.end == 4
    assert result.score == 0.75
    assert result.analysis_explanation is None
    assert result.recognition_metadata == {}
    assert RecognizerResult.IS_SCORE_ENHANCED_BY_CONTEXT_KEY == "is_score_enhanced_by_context"


def test_recognizer_result_keyword_with_explanation_and_metadata():
    explanation = AnalysisExplanation("Rec", 0.5, "why")
    result = RecognizerResult(
        entity_type="PHONE_NUMBER",
        start=0,
        end=9,
        score=0.9,
        analysis_explanation=explanation,
        recognition_metadata={"recognizer_name": "Rec"},
    )
    assert result.analysis_explanation is explanation
    assert result.recognition_metadata == {"recognizer_name": "Rec"}
    assert result.to_dict()["entity_type"] == "PHONE_NUMBER"


def test_analysis_explanation_positional_and_keyword_defaults():
    explanation = AnalysisExplanation("Rec", 0.5, "text")
    assert explanation.recognizer == "Rec"
    assert explanation.original_score == 0.5
    assert explanation.textual_explanation == "text"
    assert explanation.score is None
    assert explanation.pattern_name is None
    assert explanation.pattern is None
    assert explanation.validation_result is None

    keyword = AnalysisExplanation(
        recognizer="Rec",
        original_score=0.1,
        textual_explanation="why",
        score=0.2,
        pattern_name="p",
        pattern="x+",
        validation_result=True,
    )
    assert keyword.score == 0.2
    assert keyword.pattern_name == "p"
    assert keyword.pattern == "x+"
    assert keyword.validation_result is True


@pytest.mark.parametrize("name", VALID_OPERATOR_NAMES)
def test_operator_config_accepts_known_operators(name):
    config = OperatorConfig(name)
    assert config.operator_name == name
    assert config.params == {}


def test_operator_config_keyword_params_and_equality():
    config = OperatorConfig(operator_name="replace", params={"new_value": "[X]"})
    assert config.params == {"new_value": "[X]"}
    assert config == OperatorConfig("replace", {"new_value": "[X]"})


def test_operator_config_rejects_unknown_operator():
    with pytest.raises(ValueError, match="Unknown operator"):
        OperatorConfig("hash")


def test_operator_config_custom_without_params_constructs():
    config = OperatorConfig("custom")
    assert config.operator_name == "custom"
    assert config.params == {}


def test_operator_result_positional_and_keyword():
    item = OperatorResult(0, 4, "PERSON", "<PERSON>", "replace", 0.8)
    assert (item.start, item.end, item.entity_type) == (0, 4, "PERSON")
    assert item.text == "<PERSON>"
    assert item.operator == "replace"
    assert item.score == 0.8
    assert item.to_dict()["entity_type"] == "PERSON"

    defaults = OperatorResult(start=1, end=2, entity_type="X")
    assert defaults.text is None
    assert defaults.operator is None
    assert defaults.score is None


def test_engine_result_defaults_and_keyword():
    empty = EngineResult()
    assert empty.text == ""
    assert empty.items == []
    other = EngineResult()
    assert other.items is not empty.items
    item = OperatorResult(0, 1, "X", "<X>", "replace")
    result = EngineResult(text="<X>", items=[item])
    assert result.text == "<X>"
    assert result.items == [item]
