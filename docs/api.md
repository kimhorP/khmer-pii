# Python API

## `analyze()`

```python
from khmer_pii import analyze

text = "លោក សុខ ដារា ទូរសព្ទ 012 345 678"
for result in analyze(text):
    print(
        result.entity_type, result.start, result.end, result.score, text[result.start : result.end]
    )
```

```text
PERSON 4 12 0.7 សុខ ដារា
PHONE_NUMBER 21 32 0.85 012 345 678
```

`analyze()` returns a list of Presidio `RecognizerResult` objects sorted by `start`. Each result has `entity_type`, `start`, `end`, `score`, and `recognition_metadata`. Offsets are Python string indices into the original text; Khmer digits and zero-width spaces are normalized internally without changing offsets.

Metadata includes `recognizer_name`, `language`, `matched_text`, `normalized_value`, `context_hit`, and `conflict_hit`. Recognizers may add fields such as `competing_types`, `overlaps`, `validated`, `given_name_known`, `labeled_overlong`, and person context fields. When spans merge into a union, fields that described a shorter span (`matched_text`, `normalized_value`) can be absent; `competing_types` records other entity types on the same span and `overlaps` records different-type overlapping spans. Scores are heuristic, not calibrated probabilities.

## `redact()`

```python
from khmer_pii import redact

text = "លោក សុខ ដារា ទូរសព្ទ 012 345 678"
result = redact(text)
print(result.text)
# លោក <PERSON> ទូរសព្ទ <PHONE_NUMBER>
print(sorted((item.entity_type, item.operator, item.text) for item in result.items))
# [('PERSON', 'replace', '<PERSON>'), ('PHONE_NUMBER', 'replace', '<PHONE_NUMBER>')]
```

`redact()` returns a Presidio `EngineResult`: `.text` is the redacted string and `.items` are Presidio `OperatorResult` objects for the transformed output (`entity_type`, `operator`, `text`, `start`, `end`). Item offsets refer to the redacted output; use `analyze()` when you need original-text spans.

Signature:

```python
redact(
    text: str,
    profile: str = "khmer",
    entities: list[str] | None = None,
    operators: dict[str, OperatorConfig] | None = None,
    english_analyzer=None,
) -> EngineResult
```

- With `operators=None`, each span is replaced with `<ENTITY_TYPE>`.
- Pass Presidio `OperatorConfig` values for custom behavior. `DEFAULT` is the fallback for entity types without a specific entry.
- `entities` filters detection, for example `redact(text, entities=["PHONE_NUMBER"])`.
- `english_analyzer` is used by the `bilingual` profile.
- Non-string `text` raises `TypeError`; blank text returns an unchanged result with no items; an unknown profile raises `ValueError`. Text with no detections is returned byte-for-byte unchanged.
- Adjacent same-type spans are redacted separately, even when separated only by spaces. A fallback keeps this behavior on older `presidio-anonymizer` releases.

### Custom operators

```python
from presidio_anonymizer.entities import OperatorConfig
from khmer_pii import redact

text = "លោក សុខ ដារា ទូរសព្ទ 012 345 678"
result = redact(
    text,
    operators={
        "PERSON": OperatorConfig("redact"),
        "DEFAULT": OperatorConfig("replace", {"new_value": "[PII]"}),
    },
)
print(result.text)
# លោក  ទូរសព្ទ [PII]
```

Presidio's built-in operators such as `replace`, `redact`, `mask`, and `keep` work here. The CLI style helper maps `placeholder`, `redact`, and `mask` to these operators with a full-span mask.

### Overlap and operator rules

Detected spans are resolved before redaction:

- Same-type overlapping spans merge into one union span. Different-type overlaps are kept and annotated with `overlaps`.
- When an operator map gives overlapping different-type spans different operators, `redact()` merges the connected overlap group into a union span and applies the strictest operator: `keep`, then `replace`, `custom`/`hash`/`encrypt`, full `mask`, then `redact`. A partial `mask` ranks below `replace` and is upgraded to a full mask if it wins an overlap.
- A `custom` operator on an overlapping span, or equal-rank operators with different settings (for example, two different `replace` values), raises `ValueError` instead of guessing. Use one operator or `DEFAULT` for overlapping types.

## Exported names

Public names exported from `khmer_pii`:

- `analyze(text, profile="khmer", entities=None, english_analyzer=None)` returns a list of Presidio `RecognizerResult` objects.
- `redact(text, profile="khmer", entities=None, operators=None, english_analyzer=None)` returns a Presidio `EngineResult`.
- `get_recognizers(profile="khmer")` returns the pack's recognizers for `khmer` (including the person baseline) or `english` (structured recognizers only). It raises `ValueError` for `bilingual` and does not include Presidio's stock recognizers or email recognizer.
- `build_analyzer(profile="khmer", nlp_engine=None)` returns a Presidio `AnalyzerEngine` for `khmer` or `english`. Pass a Presidio NLP engine (for example `SpacyNlpEngine` with an English model) to enable model-backed English NER. It raises `ValueError` for `bilingual`.
- `build_bilingual_analyzer(english_analyzer=None)` returns a `BilingualAnalyzer`.
- `BilingualAnalyzer(english_analyzer=None, khmer_analyzer=None)` with `.analyze(text, entities=None)`.
- `build_latin_view(text)` returns a same-length string with Khmer-script characters replaced by spaces. The bilingual profile uses it before English NER.

`analyze()` and `redact()` build a blank spaCy engine for `profile="english"`, so they do not run model-backed English NER. For English NER in Python, pass an English `AnalyzerEngine` as `english_analyzer` with `profile="bilingual"`, or call `build_analyzer("english", nlp_engine=SpacyNlpEngine(...))` and analyze with `language="en"`. The CLI handles `--spacy-model` for all three profiles.

## Optional English model

`en_core_web_sm` is the model used in the evaluation reports. It is not a runtime dependency, and the model version must match your spaCy version (the reports used `en_core_web_sm` 3.8.0 with spaCy 3.8.x).

With a pip-based environment:

```bash
python -m spacy download en_core_web_sm
```

With `uv`:

```bash
uv pip install "en-core-web-sm @ https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl"
```

Pass the installed package name or a local model path as `--spacy-model en_core_web_sm` to `detect`, `redact`, or `eval`.
