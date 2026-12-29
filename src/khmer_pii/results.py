"""Result and operator types for the khmer-pii analyzer and redactor."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class AnalysisExplanation:
    """Explain how a recognizer produced a result."""

    recognizer: str
    original_score: float
    textual_explanation: str
    score: float | None = None
    pattern_name: str | None = None
    pattern: str | None = None
    validation_result: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class RecognizerResult:
    """One entity span detected by a recognizer."""

    entity_type: str
    start: int
    end: int
    score: float
    analysis_explanation: AnalysisExplanation | None = None
    recognition_metadata: dict[str, Any] = field(default_factory=dict)

    IS_SCORE_ENHANCED_BY_CONTEXT_KEY = "is_score_enhanced_by_context"

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


VALID_OPERATOR_NAMES = ("replace", "redact", "mask", "keep", "custom")


class OperatorConfig:
    """Configuration for one redaction operator."""

    def __init__(self, operator_name: str, params: dict[str, Any] | None = None) -> None:
        if operator_name not in VALID_OPERATOR_NAMES:
            valid = ", ".join(repr(name) for name in VALID_OPERATOR_NAMES)
            raise ValueError(f"Unknown operator {operator_name!r}. Valid operators are: {valid}.")
        self.operator_name = operator_name
        self.params = params if params is not None else {}

    def __repr__(self) -> str:
        return f"operator_name: {self.operator_name}, params: {self.params}"

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, OperatorConfig):
            return NotImplemented
        return self.operator_name == other.operator_name and self.params == other.params


@dataclass
class OperatorResult:
    """One span replacement produced by the redactor."""

    start: int
    end: int
    entity_type: str
    text: str | None = None
    operator: str | None = None
    score: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class EngineResult:
    """Redacted text and the spans that were replaced."""

    text: str = ""
    items: list[OperatorResult] = field(default_factory=list)
