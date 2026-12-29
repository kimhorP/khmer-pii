"""Profiles, analyzer builders, and the public analyze helper."""

from __future__ import annotations

from .analyzer import MAX_TEXT_LENGTH, AnalyzerEngine, RecognizerRegistry
from .recognizers import (
    KhmerAddressRecognizer,
    KhmerBankAccountRecognizer,
    KhmerDateOfBirthRecognizer,
    KhmerNationalIdRecognizer,
    KhmerPassportRecognizer,
    KhmerPersonRecognizer,
    KhmerPhoneRecognizer,
    resolve_overlaps,
)
from .recognizers.email import KhmerEmailRecognizer
from .recognizers.spacy_ner import SpacyNerRecognizer

PROFILES = ("khmer", "english", "bilingual")
_LANGUAGE_BY_PROFILE = {"khmer": "km", "english": "en"}


def _validate_text_length(text: str) -> None:
    if len(text) > MAX_TEXT_LENGTH:
        raise ValueError(
            f"Text of length {len(text)} exceeds maximum of {MAX_TEXT_LENGTH} characters."
        )


def _validate_profile(profile: str) -> None:
    if profile not in PROFILES:
        valid = ", ".join(repr(name) for name in PROFILES)
        raise ValueError(f"Unknown profile {profile!r}. Valid profiles are: {valid}.")


def get_recognizers(profile: str = "khmer") -> list:
    """Return the pack's recognizers configured for ``khmer`` or ``english``."""
    if profile == "bilingual":
        raise ValueError(
            "The bilingual profile is not a flat recognizer list; "
            "use build_bilingual_analyzer() instead."
        )
    _validate_profile(profile)
    language = _LANGUAGE_BY_PROFILE[profile]
    recognizers = [
        KhmerPhoneRecognizer(supported_language=language),
        KhmerNationalIdRecognizer(supported_language=language),
        KhmerBankAccountRecognizer(supported_language=language),
        KhmerPassportRecognizer(supported_language=language),
        KhmerAddressRecognizer(supported_language=language),
        KhmerDateOfBirthRecognizer(supported_language=language),
    ]
    if profile == "khmer":
        recognizers.append(KhmerPersonRecognizer(supported_language=language))
    return recognizers


def build_analyzer(profile: str = "khmer", spacy_model: str | None = None) -> AnalyzerEngine:
    """Build an ``AnalyzerEngine`` for the requested profile."""
    if profile == "bilingual":
        raise ValueError(
            "The bilingual profile is not a single AnalyzerEngine; "
            "use build_bilingual_analyzer() instead."
        )
    _validate_profile(profile)

    if profile == "khmer":
        recognizers = get_recognizers("khmer")
        recognizers.append(KhmerEmailRecognizer(supported_language="km"))
        registry = RecognizerRegistry(recognizers=recognizers, supported_languages=["km"])
        return AnalyzerEngine(registry=registry, supported_languages=["km"])

    recognizers = get_recognizers("english")
    recognizers.append(KhmerEmailRecognizer(supported_language="en"))
    if spacy_model is not None:
        recognizers.append(SpacyNerRecognizer(model=spacy_model))
    registry = RecognizerRegistry(recognizers=recognizers, supported_languages=["en"])
    return AnalyzerEngine(registry=registry, supported_languages=["en"])


def build_bilingual_analyzer(english_analyzer=None):
    """Return a ``BilingualAnalyzer`` wrapping a Khmer analyzer and an optional English one."""
    from .bilingual import BilingualAnalyzer

    return BilingualAnalyzer(english_analyzer=english_analyzer)


def analyze(
    text: str,
    profile: str = "khmer",
    entities: list[str] | None = None,
    english_analyzer=None,
) -> list:
    """Analyze ``text`` with the requested profile and return resolved results."""
    _validate_profile(profile)
    if not isinstance(text, str):
        raise TypeError(f"text must be a string, got {type(text).__name__}")
    _validate_text_length(text)
    if not text.strip():
        return []

    if profile == "bilingual":
        return build_bilingual_analyzer(english_analyzer=english_analyzer).analyze(
            text, entities=entities
        )

    analyzer = build_analyzer(profile)
    language = _LANGUAGE_BY_PROFILE[profile]
    results = analyzer.analyze(text=text, language=language, entities=entities)
    return resolve_overlaps(list(results))
