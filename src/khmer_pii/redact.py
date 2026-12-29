"""Redaction built on the pack's analyzers and result types."""

from __future__ import annotations

import copy
import re
import sys

from .profiles import analyze
from .recognizers import resolve_overlaps
from .results import EngineResult, OperatorConfig, OperatorResult

STYLES = ("placeholder", "redact", "mask")
_MASK_PARAMS = {"masking_char": "*", "chars_to_mask": sys.maxsize, "from_end": False}
_ENTITY_TYPE_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")


def _validate_results(text: str, results: list) -> None:
    """Reject malformed result spans before any operator or vault writes."""
    for result in results:
        entity_type = getattr(result, "entity_type", None)
        if not isinstance(entity_type, str) or _ENTITY_TYPE_RE.fullmatch(entity_type) is None:
            raise ValueError(
                f"Invalid entity_type {entity_type!r} in result; "
                "expected an uppercase identifier matching ^[A-Z][A-Z0-9_]*$."
            )
        start = getattr(result, "start", None)
        end = getattr(result, "end", None)
        if isinstance(start, bool) or not isinstance(start, int):
            raise ValueError(  # noqa: TRY004 - result validation errors are ValueErrors
                f"Result span start must be an integer, got {start!r}."
            )
        if isinstance(end, bool) or not isinstance(end, int):
            raise ValueError(  # noqa: TRY004 - result validation errors are ValueErrors
                f"Result span end must be an integer, got {end!r}."
            )
        if not (0 <= start < end <= len(text)):
            raise ValueError(
                f"Result span [{start}, {end}) is out of range for text of length {len(text)}."
            )
        if not text[start:end].strip():
            raise ValueError(f"Result span [{start}, {end}) must contain non-whitespace text.")
        metadata = getattr(result, "recognition_metadata", None)
        if metadata is not None:
            competing_types = metadata.get("competing_types")
            if competing_types is not None:
                if not isinstance(competing_types, (list, tuple)):
                    raise ValueError(
                        f"Invalid competing_types {competing_types!r} in result; "
                        "expected a list of entity types."
                    )
                for competing_type in competing_types:
                    if (
                        not isinstance(competing_type, str)
                        or _ENTITY_TYPE_RE.fullmatch(competing_type) is None
                    ):
                        raise ValueError(
                            f"Invalid competing type {competing_type!r} in result; "
                            "expected an uppercase identifier matching ^[A-Z][A-Z0-9_]*$."
                        )


def build_operators(
    style: str = "placeholder", placeholder: str | None = None
) -> dict[str, OperatorConfig]:
    """Map a CLI or demo style name to operator configuration.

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
    if name == "redact":
        return (1, 4)
    raise ValueError(f"Unsupported operator {name!r}.")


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

    Overlapping spans only change behavior with a mixed operator map, where a
    ``keep`` span could hide a ``redact`` or ``mask`` span and leave PII exposed.
    For any connected group of overlapping spans, this applies the strictest
    operator to the union span instead. Distinct operators of equal protection
    rank over the same overlap raise ``ValueError`` because the intended output
    is ambiguous. Partial masks are upgraded to full masks when selected for an
    overlap, and overlapping custom operators are rejected because their
    coverage cannot be guaranteed.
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
    overrides: dict[int, OperatorConfig] = {}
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
        upgraded_config: OperatorConfig | None = None
        if (
            is_overlap
            and chosen_config.operator_name == "mask"
            and not _mask_covers_span(chosen_config, union_length)
        ):
            upgraded_config = _full_mask_config(chosen_config)

        if (
            len(component) == 1
            and chosen_type == component[0][0].entity_type
            and upgraded_config is None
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
        if upgraded_config is not None:
            overrides[id(merged)] = upgraded_config
        resolved.append(merged)

    resolved.sort(key=lambda item: (item.start, item.end, -float(item.score), item.entity_type))
    return resolved, overrides


def _resolve_spans(
    results: list,
    operators: dict[str, OperatorConfig] | None,
) -> tuple[list, dict[str, OperatorConfig], dict[int, OperatorConfig]]:
    """Resolve overlaps and operator conflicts into non-overlapping spans."""
    prepared = resolve_overlaps(list(results))
    effective_operators = operators if operators else {"DEFAULT": OperatorConfig("replace")}
    prepared, overrides = _resolve_operator_conflicts(prepared, effective_operators)
    return prepared, effective_operators, overrides


def _prepare_with_operators(
    results: list,
    operators: dict[str, OperatorConfig] | None,
) -> tuple[list, dict[str, OperatorConfig]]:
    return _resolve_spans(results, operators)


def _apply_mask(span_text: str, params: dict) -> str:
    masking_char = params.get("masking_char")
    if not isinstance(masking_char, str) or len(masking_char) != 1:
        raise ValueError("mask operator requires masking_char to be a one-character string.")
    chars_to_mask = params.get("chars_to_mask")
    if not isinstance(chars_to_mask, int) or isinstance(chars_to_mask, bool):
        raise ValueError(  # noqa: TRY004 - operator config errors are ValueErrors
            "mask operator requires chars_to_mask to be an integer."
        )
    from_end = params.get("from_end")
    if not isinstance(from_end, bool):
        raise ValueError(  # noqa: TRY004 - operator config errors are ValueErrors
            "mask operator requires from_end to be a boolean."
        )

    count = max(0, min(chars_to_mask, len(span_text)))
    if count == 0:
        return span_text
    if from_end:
        return span_text[: len(span_text) - count] + masking_char * count
    return masking_char * count + span_text[count:]


def _apply_operator(config: OperatorConfig, span_text: str, entity_type: str) -> str:
    name = config.operator_name
    params = config.params or {}
    if name == "replace":
        new_value = params.get("new_value")
        if new_value:
            if not isinstance(new_value, str):
                raise ValueError("replace operator requires new_value to be a string.")
            return new_value
        return f"<{entity_type}>"
    if name == "redact":
        return ""
    if name == "mask":
        return _apply_mask(span_text, params)
    if name == "keep":
        return span_text
    if name == "custom":
        func = params.get("lambda")
        if not callable(func):
            raise ValueError("custom operator requires a callable 'lambda' parameter.")
        replacement = func(span_text)
        if not isinstance(replacement, str):
            raise ValueError("custom operator must return a string.")
        return replacement
    raise ValueError(f"Unsupported operator {name!r}.")


def _apply_operators(
    text: str,
    results: list,
    operators: dict[str, OperatorConfig],
    overrides: dict[int, OperatorConfig] | None = None,
) -> EngineResult:
    parts: list[str] = []
    items: list[OperatorResult] = []
    cursor = 0
    output_length = 0
    for result in sorted(results, key=lambda item: (item.start, item.end)):
        unchanged = text[cursor : result.start]
        parts.append(unchanged)
        output_length += len(unchanged)
        span_text = text[result.start : result.end]
        config = overrides.get(id(result)) if overrides else None
        if config is None:
            config = _operator_config(result.entity_type, operators)
        replacement = _apply_operator(config, span_text, result.entity_type)
        item_start = output_length
        parts.append(replacement)
        output_length += len(replacement)
        items.append(
            OperatorResult(
                start=item_start,
                end=output_length,
                entity_type=result.entity_type,
                text=replacement,
                operator=config.operator_name,
                score=float(result.score) if result.score is not None else None,
            )
        )
        cursor = result.end
    parts.append(text[cursor:])
    return EngineResult(text="".join(parts), items=items)


def redact_results(
    text: str,
    results: list,
    operators: dict[str, OperatorConfig] | None = None,
) -> EngineResult:
    """Anonymize already-detected analyzer results."""
    result_list = list(results)
    _validate_results(text, result_list)
    prepared, effective_operators, overrides = _resolve_spans(result_list, operators)
    return _apply_operators(text, prepared, effective_operators, overrides)


def redact_analyzed(
    text: str,
    results: list,
    operators: dict[str, OperatorConfig] | None = None,
) -> tuple[EngineResult, list]:
    """Anonymize precomputed results and return the spans that were applied."""
    result_list = list(results)
    _validate_results(text, result_list)
    prepared, effective_operators, overrides = _resolve_spans(result_list, operators)
    return _apply_operators(text, prepared, effective_operators, overrides), prepared


def redact(
    text: str,
    profile: str = "khmer",
    entities: list[str] | None = None,
    operators: dict[str, OperatorConfig] | None = None,
    english_analyzer=None,
) -> EngineResult:
    """Detect and redact PII in ``text``, returning an ``EngineResult``.

    With ``operators=None`` each span is replaced with ``<ENTITY_TYPE>``. Pass
    ``OperatorConfig`` values for custom replacement, redaction, or masking.
    """
    results = analyze(
        text,
        profile=profile,
        entities=entities,
        english_analyzer=english_analyzer,
    )
    return redact_results(text, results, operators)
