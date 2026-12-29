"""Small analyzer core used by the khmer-pii profiles."""

from __future__ import annotations

from typing import Any

MAX_TEXT_LENGTH = 5_000_000


def _validate_text_length(text: str) -> None:
    if len(text) > MAX_TEXT_LENGTH:
        raise ValueError(
            f"Text of length {len(text)} exceeds maximum of {MAX_TEXT_LENGTH} characters."
        )


class EntityRecognizer:
    """Base class for recognizers with a small shared interface."""

    def __init__(
        self,
        supported_entities: list[str] | tuple[str, ...],
        supported_language: str = "en",
        name: str | None = None,
        version: str = "0.0.1",
        context: list[str] | tuple[str, ...] | None = None,
    ) -> None:
        self.name = name or type(self).__name__
        self.supported_entities = list(supported_entities)
        self.supported_language = supported_language
        self.version = version
        self.context = list(context) if context else []

    def get_supported_entities(self) -> list[str]:
        return list(self.supported_entities)

    def load(self) -> None:
        return None

    def analyze(self, text: str, entities: list[str] | None, nlp_artifacts: Any = None) -> list:
        raise NotImplementedError


class RecognizerRegistry:
    """Collection of recognizers filtered by language and entity type."""

    def __init__(
        self,
        recognizers: list[EntityRecognizer] | None = None,
        supported_languages: list[str] | None = None,
    ) -> None:
        self.recognizers = list(recognizers) if recognizers else []
        self.supported_languages = list(supported_languages) if supported_languages else []

    def add_recognizer(self, recognizer: EntityRecognizer) -> None:
        self.recognizers.append(recognizer)

    def get_recognizers(
        self,
        language: str | None = None,
        entities: list[str] | None = None,
    ) -> list[EntityRecognizer]:
        matched: list[EntityRecognizer] = []
        for recognizer in self.recognizers:
            if language is not None and recognizer.supported_language != language:
                continue
            if entities:
                supported = recognizer.get_supported_entities()
                if not any(entity in supported for entity in entities):
                    continue
            matched.append(recognizer)
        return matched


class AnalyzerEngine:
    """Run the registry's matching recognizers and concatenate their results."""

    def __init__(
        self,
        registry: RecognizerRegistry | None = None,
        supported_languages: list[str] | None = None,
    ) -> None:
        self.registry = registry if registry is not None else RecognizerRegistry()
        if supported_languages is not None:
            self.supported_languages = list(supported_languages)
        elif self.registry.supported_languages:
            self.supported_languages = list(self.registry.supported_languages)
        else:
            self.supported_languages = ["en"]

    def analyze(
        self,
        text: str,
        language: str,
        entities: list[str] | None = None,
    ) -> list:
        if not isinstance(text, str):
            raise TypeError(f"text must be a string, got {type(text).__name__}")
        _validate_text_length(text)
        if language not in self.supported_languages:
            return []
        results: list = []
        for recognizer in self.registry.get_recognizers(language=language, entities=entities):
            results.extend(recognizer.analyze(text=text, entities=entities, nlp_artifacts=None))
        return results
