"""Profiles, analyzer builders, and the public analyze helper."""

from __future__ import annotations

from presidio_analyzer import AnalyzerEngine, RecognizerRegistry
from presidio_analyzer.predefined_recognizers import EmailRecognizer

from .engine import BlankEnglishNlpEngine, KhmerNlpEngine, NoOpContextAwareEnhancer
from .recognizers import (
    KhmerAddressRecognizer,
    KhmerBankAccountRecognizer,
    KhmerNationalIdRecognizer,
    KhmerPassportRecognizer,
    KhmerPersonRecognizer,
    KhmerPhoneRecognizer,
    resolve_overlaps,
)

PROFILES = ("khmer", "english", "bilingual")
_LANGUAGE_BY_PROFILE = {"khmer": "km", "english": "en"}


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
    ]
    if profile == "khmer":
        recognizers.append(KhmerPersonRecognizer(supported_language=language))
    return recognizers


def build_analyzer(profile: str = "khmer", nlp_engine=None) -> AnalyzerEngine:
    """Build a Presidio ``AnalyzerEngine`` for the requested profile."""
    if profile == "bilingual":
        raise ValueError(
            "The bilingual profile is not a single AnalyzerEngine; "
            "use build_bilingual_analyzer() instead."
        )
    _validate_profile(profile)

    if profile == "khmer":
        engine = nlp_engine if nlp_engine is not None else KhmerNlpEngine()
        recognizers = get_recognizers("khmer")
        recognizers.append(EmailRecognizer(supported_language="km"))
        registry = RecognizerRegistry(recognizers=recognizers, supported_languages=["km"])
        return AnalyzerEngine(
            registry=registry,
            nlp_engine=engine,
            supported_languages=["km"],
            context_aware_enhancer=NoOpContextAwareEnhancer(),
        )

    # English profile: pack structured recognizers registered for "en".
    if nlp_engine is not None:
        analyzer = AnalyzerEngine(nlp_engine=nlp_engine, supported_languages=["en"])
    else:
        analyzer = AnalyzerEngine(
            nlp_engine=BlankEnglishNlpEngine(),
            supported_languages=["en"],
            context_aware_enhancer=NoOpContextAwareEnhancer(),
        )
    for recognizer in get_recognizers("english"):
        analyzer.registry.add_recognizer(recognizer)
    return analyzer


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
