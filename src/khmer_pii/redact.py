"""Redaction built on Presidio's anonymizer and the pack's analyzers."""

from __future__ import annotations

import copy
import inspect
import sys

from presidio_anonymizer import AnonymizerEngine
from presidio_anonymizer.entities import EngineResult, OperatorConfig

from .profiles import analyze
from .recognizers import resolve_overlaps

_ANONYMIZE_SUPPORTS_MERGE_FLAG = (
    "merge_entities_with_spaces" in inspect.signature(AnonymizerEngine.anonymize).parameters
)

STYLES = ("placeholder", "redact", "mask")
_MASK_PARAMS = {"masking_char": "*", "chars_to_mask": sys.maxsize, "from_end": False}


def build_operators(
    style: str = "placeholder", placeholder: str | None = None
) -> dict[str, OperatorConfig]:
    """Map a CLI or demo style name to Presidio operator configuration.

    ``placeholder`` replaces spans with ``<ENTITY_TYPE>``, or with ``placeholder``
    for every entity when supplied. ``redact`` removes spans and ``mask`` replaces
    every character with ``*``.
    """
    if style not in STYLES:
        valid = ", ".join(repr(name) for name in STYLES)
        raise ValueError(f"Unknown style {style!r}. Valid styles are: {valid}.")

    if style == "placeholder":
        if placeholder:
            return {"DEFAULT": OperatorConfig("replace", {"new_value": placeholder})}
        return {"DEFAULT": OperatorConfig("replace")}
    if style == "redact":
        return {"DEFAULT": OperatorConfig("redact")}
    return {"DEFAULT": OperatorConfig("mask", dict(_MASK_PARAMS))}


def _operator_config(entity_type: str, operators: dict[str, OperatorConfig]) -> OperatorConfig:
    config = operators.get(entity_type)
    if config is None:
        config = operators.get("DEFAULT")
    if config is None:
        config = OperatorConfig("replace")
    return config


def _mask_covers_span(config: OperatorConfig, span_length: int) -> bool:
    chars_to_mask = (config.params or {}).get("chars_to_mask")
    if not isinstance(chars_to_mask, int) or isinstance(chars_to_mask, bool):
        return False
    return chars_to_mask >= span_length


def _operator_rank(config: OperatorConfig, span_length: int) -> tuple[int, int]:
    name = config.operator_name
    if name == "keep":
        return (0, 0)
    if name == "mask":
        if _mask_covers_span(config, span_length):
            return (1, 3)
        return (0, 1)
    if name == "replace":
        return (1, 1)
    if name == "custom":
        return (1, 2)
    if name in {"hash", "encrypt", "surrogate_ahds"}:
        return (1, 2)
    if name == "redact":
        return (1, 4)
    return (1, 2)


def _full_mask_config(config: OperatorConfig) -> OperatorConfig:
    params = dict(config.params or {})
    params["masking_char"] = params.get("masking_char", "*")
    params["chars_to_mask"] = sys.maxsize
    params["from_end"] = bool(params.get("from_end", False))
    return OperatorConfig("mask", params)


def _config_key(config: OperatorConfig) -> tuple[str, str]:
    params = config.params or {}
    return (
        config.operator_name,
        repr(sorted((str(key), repr(value)) for key, value in params.items())),
    )


def _entry_types(result) -> list[str]:
    metadata = result.recognition_metadata or {}
    types = [result.entity_type]
    for competing in metadata.get("competing_types", []) or []:
        if competing not in types:
            types.append(competing)
    return types


def _choose_component_entity(
    component: list[tuple[object, list[str]]],
    top_types: list[str],
) -> str:
    candidates: list[tuple[tuple[int, float, int, int], str]] = []
    for result, types in component:
        length = result.end - result.start
        score = float(result.score)
        for index, entity_type in enumerate(types):
            if entity_type not in top_types:
                continue
            priority = (length, score, -result.start, -index)
            candidates.append((priority, entity_type))
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def _resolve_operator_conflicts(
    results: list, operators: dict[str, OperatorConfig]
) -> tuple[list, dict[str, OperatorConfig]]:
    """Collapse overlapping results using the strictest applicable operator.

    Presidio suppresses contained or tied spans before applying operators. With a
    mixed operator map that can let a ``keep`` span hide a ``redact`` or ``mask``
    span, leaving PII exposed. For any connected group of overlapping spans, this
    applies the strictest operator to the union span instead. Distinct operators
    of equal protection rank over the same overlap raise ``ValueError`` because
    the intended output is ambiguous. Partial masks are upgraded to full masks
    when selected for an overlap, and overlapping custom operators are rejected
    because their coverage cannot be guaranteed.
    """
    entries = [(result, _entry_types(result)) for result in results]
    ordered = sorted(
        entries,
        key=lambda item: (
            item[0].start,
            item[0].end,
            -float(item[0].score),
            item[0].entity_type,
        ),
    )

    components: list[list[tuple[object, list[str]]]] = []
    current: list[tuple[object, list[str]]] = []
    current_end = -1
    for entry in ordered:
        result = entry[0]
        if not current:
            current = [entry]
            current_end = result.end
        elif result.start < current_end:
            current.append(entry)
            current_end = max(current_end, result.end)
        else:
            components.append(current)
            current = [entry]
            current_end = result.end
    if current:
        components.append(current)

    resolved: list = []
    overrides: dict[str, OperatorConfig] = {}
    for component in components:
        union_start = min(result.start for result, _ in component)
        union_end = max(result.end for result, _ in component)
        union_length = union_end - union_start
        result_types: dict[str, OperatorConfig] = {}
        for result, types in component:
            for entity_type in types:
                if entity_type not in result_types:
                    result_types[entity_type] = _operator_config(entity_type, operators)

        is_overlap = len(component) > 1 or len(result_types) > 1
        if is_overlap:
            custom_types = sorted(
                entity_type
                for entity_type, config in result_types.items()
                if config.operator_name == "custom"
            )
            if custom_types:
                raise ValueError(
                    "Cannot guarantee coverage for custom operator on overlapping "
                    f"entities: {', '.join(custom_types)}. Use a built-in operator "
                    "or one operator for all overlapping types."
                )

        ranks = {
            entity_type: _operator_rank(config, union_length)
            for entity_type, config in result_types.items()
        }
        max_rank = max(ranks.values())
        top_types = [entity_type for entity_type, rank in ranks.items() if rank == max_rank]
        config_keys = {_config_key(result_types[entity_type]) for entity_type in top_types}
        if len(config_keys) > 1:
            details = ", ".join(
                f"{entity_type}={result_types[entity_type].operator_name}"
                for entity_type in sorted(top_types)
            )
            raise ValueError(
                "Ambiguous mixed operators for overlapping entities: "
                f"{details}. Use one operator or DEFAULT for overlapping types."
            )

        chosen_type = _choose_component_entity(component, top_types)
        chosen_config = result_types[chosen_type]
        if (
            is_overlap
            and chosen_config.operator_name == "mask"
            and not _mask_covers_span(chosen_config, union_length)
        ):
            chosen_config = _full_mask_config(chosen_config)
            overrides[chosen_type] = chosen_config

        if (
            len(component) == 1
            and chosen_type == component[0][0].entity_type
            and chosen_type not in overrides
        ):
            resolved.append(component[0][0])
            continue

        all_types = list(result_types)
        base = max(
            (result for result, _ in component),
            key=lambda item: (
                float(item.score),
                item.end - item.start,
                -item.start,
            ),
        )
        merged = copy.copy(base)
        merged.entity_type = chosen_type
        merged.start = union_start
        merged.end = union_end
        merged.score = max(float(result.score) for result, _ in component)
        metadata = dict(base.recognition_metadata or {})
        if base.start != union_start or base.end != union_end:
            metadata.pop("matched_text", None)
            metadata.pop("normalized_value", None)
            metadata.pop("overlaps", None)
        other_types = sorted(entity_type for entity_type in all_types if entity_type != chosen_type)
        if other_types:
            metadata["competing_types"] = other_types
        else:
            metadata.pop("competing_types", None)
        merged.recognition_metadata = metadata
        resolved.append(merged)

    resolved.sort(key=lambda item: (item.start, item.end, -float(item.score), item.entity_type))
    return resolved, overrides


def _prepare_with_operators(
    results: list,
    operators: dict[str, OperatorConfig] | None,
) -> tuple[list, dict[str, OperatorConfig] | None]:
    prepared = resolve_overlaps(list(results))
    effective_operators = operators
    if operators:
        prepared, overrides = _resolve_operator_conflicts(prepared, operators)
        if overrides:
            effective_operators = dict(operators)
            effective_operators.update(overrides)
    return prepared, effective_operators


def _config_with_entity_placeholder(config: OperatorConfig, entity_type: str) -> OperatorConfig:
    if config.operator_name == "replace" and not (config.params or {}).get("new_value"):
        return OperatorConfig("replace", {"new_value": f"<{entity_type}>"})
    return config


def _anonymize_without_merge_flag(
    engine: AnonymizerEngine,
    text: str,
    results: list,
    operators: dict[str, OperatorConfig] | None,
) -> EngineResult:
    """Emulate ``merge_entities_with_spaces=False`` on older anonymizer releases.

    Presidio anonymizer 2.2 releases before the flag existed always merged
    adjacent same-type spans separated by spaces. Unique temporary entity types
    prevent that merge while preserving placeholders and operators.
    """
    if not results:
        return engine.anonymize(text=text, analyzer_results=[], operators=operators)

    mapped_operators: dict[str, OperatorConfig] = {}
    original_types: dict[str, str] = {}
    transformed = []
    for index, result in enumerate(results):
        original_type = result.entity_type
        synthetic_type = f"{original_type}__khmer_pii_{index}"
        original_types[synthetic_type] = original_type
        if operators:
            config = _operator_config(original_type, operators)
            config = _config_with_entity_placeholder(config, original_type)
        else:
            config = OperatorConfig("replace", {"new_value": f"<{original_type}>"})
        mapped_operators[synthetic_type] = config
        item = copy.copy(result)
        item.entity_type = synthetic_type
        transformed.append(item)

    engine_result = engine.anonymize(
        text=text,
        analyzer_results=transformed,
        operators=mapped_operators,
    )
    for item in engine_result.items:
        original_type = original_types.get(item.entity_type)
        if original_type is not None:
            item.entity_type = original_type
    return engine_result


def _anonymize(
    text: str,
    results: list,
    operators: dict[str, OperatorConfig] | None = None,
) -> EngineResult:
    engine = AnonymizerEngine()
    if not _ANONYMIZE_SUPPORTS_MERGE_FLAG:
        return _anonymize_without_merge_flag(engine, text, results, operators)
    return engine.anonymize(
        text=text,
        analyzer_results=results,
        operators=operators,
        merge_entities_with_spaces=False,
    )


def redact_results(
    text: str,
    results: list,
    operators: dict[str, OperatorConfig] | None = None,
) -> EngineResult:
    """Anonymize already-detected analyzer results."""
    prepared, effective_operators = _prepare_with_operators(results, operators)
    return _anonymize(text, prepared, effective_operators)


def redact_analyzed(
    text: str,
    results: list,
    operators: dict[str, OperatorConfig] | None = None,
) -> tuple[EngineResult, list]:
    """Anonymize precomputed results and return the spans that were applied."""
    prepared, effective_operators = _prepare_with_operators(results, operators)
    return _anonymize(text, prepared, effective_operators), prepared


def redact(
    text: str,
    profile: str = "khmer",
    entities: list[str] | None = None,
    operators: dict[str, OperatorConfig] | None = None,
    english_analyzer=None,
) -> EngineResult:
    """Detect and redact PII in ``text``, returning a Presidio ``EngineResult``.

    With ``operators=None`` each span is replaced with ``<ENTITY_TYPE>``. Pass
    Presidio ``OperatorConfig`` values for custom replacement, redaction, or masking.
    """
    results = analyze(
        text,
        profile=profile,
        entities=entities,
        english_analyzer=english_analyzer,
    )
    return redact_results(text, results, operators)
