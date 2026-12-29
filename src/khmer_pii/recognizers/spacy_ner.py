"""Optional spaCy-backed English NER recognizer.

spaCy is imported lazily so the base package stays model-free.
"""

from __future__ import annotations

from ..analyzer import EntityRecognizer
from ..results import AnalysisExplanation, RecognizerResult

_LABEL_MAP = {
    "PER": "PERSON",
    "PERSON": "PERSON",
    "LOC": "LOCATION",
    "LOCATION": "LOCATION",
    "GPE": "LOCATION",
    "FAC": "LOCATION",
    "ORG": "ORGANIZATION",
    "DATE": "DATE_TIME",
    "TIME": "DATE_TIME",
    "NORP": "NRP",
}


class SpacyNerRecognizer(EntityRecognizer):
    """Run a spaCy English pipeline and map its entities to pack types."""

    SUPPORTED_ENTITIES = ("PERSON", "LOCATION", "ORGANIZATION", "DATE_TIME", "NRP")
    ner_strength = 0.85

    def __init__(
        self,
        model: str = "en_core_web_sm",
        *,
        ner_strength: float = 0.85,
        name: str | None = None,
        supported_language: str = "en",
        context: list[str] | tuple[str, ...] | None = None,
    ) -> None:
        try:
            import spacy
        except ImportError as exc:
            raise RuntimeError(
                "spaCy is not installed. English NER requires the optional extra: "
                "pip install 'khmer-pii[english]'"
            ) from exc

        try:
            self.nlp = spacy.load(model)
        except OSError as exc:
            raise RuntimeError(
                f"spaCy model {model!r} is not installed or could not be loaded. "
                f"Install it with `python -m spacy download {model}` or pass a path "
                "to a local model."
            ) from exc

        self.model = model
        self.ner_strength = ner_strength
        super().__init__(
            supported_entities=list(self.SUPPORTED_ENTITIES),
            supported_language=supported_language,
            name=name or type(self).__name__,
            context=context,
        )

    def analyze(self, text: str, entities: list[str] | None, nlp_artifacts=None) -> list:
        if not text:
            return []
        if entities and not any(entity in entities for entity in self.supported_entities):
            return []

        doc = self.nlp(text)
        results: list[RecognizerResult] = []
        for ent in doc.ents:
            entity_type = _LABEL_MAP.get(ent.label_)
            if entity_type is None:
                continue
            if entities and entity_type not in entities:
                continue
            results.append(
                RecognizerResult(
                    entity_type=entity_type,
                    start=ent.start_char,
                    end=ent.end_char,
                    score=float(self.ner_strength),
                    analysis_explanation=AnalysisExplanation(
                        recognizer=self.name,
                        original_score=float(self.ner_strength),
                        textual_explanation=f"Detected by {self.name}",
                    ),
                    recognition_metadata={
                        "recognizer_name": self.name,
                        "language": self.supported_language,
                    },
                )
            )
        return results
