"""Model-free blank NLP engines for Khmer and English."""

from __future__ import annotations

import spacy
from presidio_analyzer.context_aware_enhancers import ContextAwareEnhancer
from presidio_analyzer.nlp_engine import SpacyNlpEngine
from spacy.language import Language


class KhmerBlankLanguage(Language):
    """Minimal spaCy language for Khmer: tokenizer only, no entities, no data files."""

    lang = "km"


class BlankNlpEngine(SpacyNlpEngine):
    """SpacyNlpEngine that builds a blank spaCy pipeline instead of loading a model."""

    def __init__(self, language: str = "km") -> None:
        self.language = language
        super().__init__(models=[{"lang_code": language, "model_name": f"blank_{language}"}])

    def _build_nlp(self):
        if self.language == "km":
            return KhmerBlankLanguage()
        return spacy.blank(self.language)

    def load(self) -> None:
        self.nlp = {self.language: self._build_nlp()}


class KhmerNlpEngine(BlankNlpEngine):
    """Khmer NLP engine: blank Khmer tokenizer, no NER, no model downloads."""

    def __init__(self) -> None:
        super().__init__(language="km")


class BlankEnglishNlpEngine(BlankNlpEngine):
    """English NLP engine with no downloaded model and no NER."""

    def __init__(self) -> None:
        super().__init__(language="en")


class NoOpContextAwareEnhancer(ContextAwareEnhancer):
    """Context enhancer that leaves recognizer scores untouched."""

    def __init__(
        self,
        context_similarity_factor: float = 0.35,
        min_score_with_context_similarity: float = 0.4,
        context_prefix_count: int = 5,
        context_suffix_count: int = 0,
    ) -> None:
        super().__init__(
            context_similarity_factor=context_similarity_factor,
            min_score_with_context_similarity=min_score_with_context_similarity,
            context_prefix_count=context_prefix_count,
            context_suffix_count=context_suffix_count,
        )

    def enhance_using_context(
        self,
        text: str,
        raw_results: list,
        nlp_artifacts=None,
        recognizers: list | None = None,
        context: list | None = None,
    ) -> list:
        return raw_results
