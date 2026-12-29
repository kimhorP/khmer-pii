# Python API

Use `khmer_pii` to detect, redact, or pseudonymize Khmer and mixed-script PII before text is sent to an LLM or agent, and to rehydrate model or agent output from the local vault when a round trip is needed.

- `analyze()` inspects detected spans, and `redact()` performs one-way redaction before a prompt.
- `Pseudonymizer.pseudonymize()` replaces spans with tokens before a prompt; `Pseudonymizer.rehydrate()` restores known tokens in the response. Keep the vault local.
- The library does not call a model or agent itself, and detection, redaction, pseudonymization, and rehydration make no network calls.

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

Signature:

```python
analyze(
    text: str,
    profile: str = "khmer",
    entities: list[str] | None = None,
    english_analyzer=None,
) -> list[RecognizerResult]
```

`analyze()` returns a list of `khmer_pii.RecognizerResult` objects sorted by `start`. Each result has `entity_type`, `start`, `end`, `score`, `analysis_explanation`, and `recognition_metadata`. Offsets are Python string indices into the original text; Khmer digits and zero-width spaces are normalized internally without changing offsets.

Metadata includes `recognizer_name`, `language`, `matched_text`, `normalized_value`, `context_hit`, and `conflict_hit`. For `DATE_OF_BIRTH`, `normalized_value` is the parsed date as `YYYY-MM-DD`. Recognizers may add fields such as `competing_types`, `overlaps`, `validated`, `given_name_known`, `labeled_overlong`, and person context fields. When spans merge into a union, fields that described a shorter span (`matched_text`, `normalized_value`) can be absent; `competing_types` records other entity types on the same span and `overlaps` records different-type overlapping spans. Scores are heuristic, not calibrated probabilities.

`MAX_TEXT_LENGTH` is `5_000_000` characters (defined in `khmer_pii.analyzer` and re-exported from `khmer_pii.profiles`). `analyze()`, `BilingualAnalyzer.analyze()`, and `AnalyzerEngine.analyze()` (including analyzers returned by `build_analyzer()`) reject longer text with `ValueError`; the message contains `exceeds maximum` (for example `Text of length 5000001 exceeds maximum of 5000000 characters.`). The exact limit is allowed, and non-string text raises `TypeError`. `redact()` and `Pseudonymizer.pseudonymize()` inherit the check through `analyze()`. Direct recognizer `.analyze()` calls are not capped. Lower-level `redact_results()`, `redact_analyzed()`, and `Pseudonymizer.pseudonymize_results()` also do not enforce this input cap.

`EMAIL_ADDRESS` detection uses an explicit ASCII local-part character set, so adjacent Khmer script or combining marks are not absorbed into the span.

`analyze()` does not load a spaCy model. For model-backed English NER in Python, build an English analyzer with `build_analyzer("english", spacy_model="en_core_web_sm")` and pass it as `english_analyzer` with `profile="bilingual"`, or call that analyzer directly with `language="en"`. With `profile="english"` and no model, only structured recognizers and email run.

## Date-of-birth detection

Both `khmer` and `english` profiles include `KhmerDateOfBirthRecognizer` (exported from `khmer_pii.recognizers`), with entity type `DATE_OF_BIRTH`. The `bilingual` profile includes it through its Khmer analyzer. The recognizer accepts an optional `today` (`datetime.date` or a callable returning one) for deterministic use; otherwise it resolves `datetime.date.today()` at analyze time.

Accepted numeric formats use a single consistent separator:

- Day-first: `dd/mm/yyyy`, `dd-mm-yyyy`, `dd.mm.yyyy`, and `dd mm yyyy`.
- Year-first: `yyyy-mm-dd`, `yyyy/mm/dd`, `yyyy.mm.dd`, and `yyyy mm dd`.
- ASCII and Khmer digits are accepted, and years must have four digits. Day-first is the default for ambiguous orders.

A candidate is returned only when all of these hold:

- It is a real calendar date (leap-year rules apply), with a year from 1900 onward and not after today.
- It is not adjacent to ASCII letters or digits.
- A positive label appears on the same line within 40 characters before the date start or 10 characters after the date end. Positive labels are `ថ្ងៃខែឆ្នាំកំណើត`, `ថ្ងៃខែកំណើត`, `ថ្ងៃកំណើត`, `កំណើត`, `DOB`, `D.O.B.`, `date of birth`, `birth date`, `birthdate`, and `born` (Latin labels are case-insensitive). ASCII Latin labels require identifier boundaries (not preceded or followed by `A-Z`, `a-z`, `0-9`, or `_`), so words such as `adobo`, `reborn`, or `dobson` do not gate a date; Khmer labels use substring matching. ASCII conflicting labels use the same boundary rule.
- No conflicting label is closer to the date, or at the same distance, than the positive label. Conflicting labels are `ថ្ងៃចេញ`, `ថ្ងៃផុតកំណត់`, `ផុតកំណត់`, `issue date`, `expiry`, and `expires`.

Bare dates, Khmer month-name dates, invalid calendar dates, future dates, and years before 1900 are never returned. Only two-digit day and month values are accepted; single-digit day or month values are not matched. Context windows stop at line breaks, so a label on one line cannot gate a date on another line and cross-line label/date pairs are not detected.

Results carry `recognizer_name` (`KhmerDateOfBirthRecognizer`), `matched_text`, `normalized_value` as the parsed ISO `YYYY-MM-DD` date, `context_hit=True`, `conflict_hit=False`, and `language`. The score is heuristic (`0.75` base by default). With default redaction, the span is replaced with `<DATE_OF_BIRTH>`.

## Result and operator types

`khmer_pii` exports its own result and operator types. They are defined in `khmer_pii.results` and re-exported from `khmer_pii`.

- `RecognizerResult(entity_type, start, end, score, analysis_explanation=None, recognition_metadata=None)`
  - `recognition_metadata` defaults to `{}`.
  - `IS_SCORE_ENHANCED_BY_CONTEXT_KEY = "is_score_enhanced_by_context"`.
  - `to_dict()` returns the fields as a dict.
- `AnalysisExplanation(recognizer, original_score, textual_explanation, score=None, pattern_name=None, pattern=None, validation_result=None)`
  - `to_dict()` returns the fields as a dict.
- `OperatorConfig(operator_name, params=None)`
  - `params` defaults to `{}`.
  - Valid names are `replace`, `redact`, `mask`, `keep`, and `custom`. An unknown name raises `ValueError` at construction.
  - Parameter validation happens when the operator is applied, so `OperatorConfig("custom")` can be constructed for overlap checks, which reject custom operators on overlapping spans before applying them.
- `OperatorResult(start, end, entity_type, text=None, operator=None, score=None)`
  - `to_dict()` returns the fields as a dict.
- `EngineResult(text="", items=None)`
  - `items` defaults to `[]`.

## Analyzer core

`khmer_pii.analyzer` contains the small analyzer core used by the profiles:

- `EntityRecognizer(supported_entities, supported_language="en", name=None, version="0.0.1", context=None)`
  - `name` defaults to the class name, `version` defaults to `"0.0.1"`, and `context` defaults to `[]`.
  - Methods: `get_supported_entities()` and `analyze(text, entities, nlp_artifacts=None)`.
- `RecognizerRegistry(recognizers=None, supported_languages=None)`
  - `.recognizers`, `.supported_languages`, `add_recognizer(recognizer)`, and `get_recognizers(language=None, entities=None)`.
  - Entity filtering returns a recognizer when any of its supported entities is requested.
- `AnalyzerEngine(registry=None, supported_languages=None)`
  - `.registry`, `.supported_languages`, and `.analyze(text, language, entities=None)`.
  - Runs matching recognizers for the requested language, passes the entity filter through, and concatenates results. It enforces `MAX_TEXT_LENGTH` with `ValueError` containing `exceeds maximum` and raises `TypeError` for non-string text; an unknown language with a valid-length string returns an empty list. It does not call `resolve_overlaps()`; the profile helpers resolve overlaps.

`build_analyzer(profile="khmer", spacy_model=None)` returns an `AnalyzerEngine`:

- `khmer`: `get_recognizers("khmer")` plus `KhmerEmailRecognizer(supported_language="km")`.
- `english`: `get_recognizers("english")` plus `KhmerEmailRecognizer(supported_language="en")`, plus `SpacyNerRecognizer(model=spacy_model)` when `spacy_model` is not `None`.
- `bilingual`: raises `ValueError` pointing to `build_bilingual_analyzer()`.

`get_recognizers(profile="khmer")` returns the pack's recognizers for `khmer` (including the person baseline) or `english` (structured recognizers only, without the person baseline). Both include the date-of-birth recognizer. It does not include the email recognizer or the optional spaCy recognizer, and raises `ValueError` for `bilingual`.

`SpacyNerRecognizer` in `khmer_pii.recognizers.spacy_ner` imports spaCy lazily and loads `spacy.load(model)` at construction. Missing spaCy raises `RuntimeError` with the `pip install 'khmer-pii[english]'` hint. A missing model raises `RuntimeError` naming the model and suggesting `python -m spacy download <model>` or a local model path. It supports `PERSON`, `LOCATION`, `ORGANIZATION`, `DATE_TIME`, and `NRP` at score 0.85, maps `PER` and `PERSON` to `PERSON`, `LOC`, `LOCATION`, `GPE`, and `FAC` to `LOCATION`, `ORG` to `ORGANIZATION`, `DATE` and `TIME` to `DATE_TIME`, and `NORP` to `NRP`, and drops other labels.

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

`redact()` returns a `khmer_pii.EngineResult`: `.text` is the redacted string and `.items` are `khmer_pii.OperatorResult` objects for the transformed output (`entity_type`, `operator`, `text`, `start`, `end`, `score`). Item offsets refer to the redacted output; use `analyze()` when you need original-text spans.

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
- Pass `OperatorConfig` values for custom behavior. `DEFAULT` is the fallback for entity types without a specific entry; if neither is present, `replace` is used.
- `entities` filters detection, for example `redact(text, entities=["PHONE_NUMBER"])`.
- `english_analyzer` is used by the `bilingual` profile.
- Non-string `text` raises `TypeError`; blank text returns an unchanged result with no items; an unknown profile raises `ValueError`. Text with no detections is returned byte-for-byte unchanged.
- Adjacent same-type spans are redacted separately, even when separated only by spaces.

### Operators

Supported `OperatorConfig` names and parameters:

- `replace`: `params["new_value"]` when it is a truthy string, otherwise `<ENTITY_TYPE>`. A truthy non-string `new_value` raises `ValueError`.
- `redact`: removes the span (empty string).
- `mask`: requires `masking_char` (one-character string), `chars_to_mask` (an `int`, not a `bool`), and `from_end` (a `bool`). `chars_to_mask` is clamped to the span length. Masking starts from the beginning, or from the end when `from_end` is true. Invalid parameters raise `ValueError`. `chars_to_mask=0` leaves the span text unchanged while still emitting an item.
- `keep`: leaves the span text unchanged.
- `custom`: calls the callable in `params["lambda"]` with the span text and requires a `str` return. A missing or non-callable `lambda`, or a non-string return, raises `ValueError`.

The `hash`, `encrypt`, and `surrogate_ahds` operators are not provided. Unknown operator names raise `ValueError` at `OperatorConfig` construction, and unsupported names applied later raise `ValueError`.

### Custom operators

```python
from khmer_pii import OperatorConfig, redact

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

The CLI style helper maps `placeholder`, `redact`, and `mask` to these operators with a full-span mask (`masking_char="*"`, `chars_to_mask=sys.maxsize`, `from_end=False`).

### Overlap and operator rules

`analyze()` resolves spans before returning them:

- Exact duplicate spans keep the highest score and record competing types.
- Same-type overlapping spans merge into one union span.
- Different-type overlaps are kept in `analyze()` output and annotated with `overlaps`.

Redaction then resolves operator conflicts for every call, including the default `replace` map:

- A connected group of overlapping or containing spans collapses into one union span. Under default redaction, a partially overlapping different-type pair therefore becomes one `<ENTITY_TYPE>` replacement, not two.
- For an overlap group, the strictest operator wins in this order: `keep`, then partial `mask`, then `replace`, then `custom`, then full `mask`, then `redact`. A partial `mask` that wins an overlap is upgraded to a full mask.
- A `custom` operator on an overlapping span raises `ValueError`, and equal-rank operators with different settings (for example, two different `replace` values) also raise `ValueError` instead of guessing. Use one operator or `DEFAULT` for overlapping types.
- When a union span replaces a shorter span, fields that described the shorter span (`matched_text`, `normalized_value`, `overlaps`) are removed from metadata. `competing_types` records other entity types on the same span.

### Result validation for custom recognizers and analyzers

`redact_results()`, `redact_analyzed()`, and `Pseudonymizer.pseudonymize_results()` validate every supplied result before applying operators or mutating a vault. Each result must satisfy:

- `entity_type` is a string matching `^[A-Z][A-Z0-9_]*$`.
- `start` and `end` are integers, not booleans.
- `0 <= start < end <= len(text)` (no negative, out-of-range, inverted, or zero-length spans).
- `text[start:end]` contains non-whitespace text.
- `recognition_metadata["competing_types"]`, when present and not `None`, is a list or tuple of entity type strings matching `^[A-Z][A-Z0-9_]*$`.

Malformed results raise `ValueError`. `pseudonymize_results()` validates before adding any vault entries. Built-in recognizers already satisfy these rules; custom recognizers or analyzers must return results that meet them when passed to these functions.

## Pseudonymization and rehydration

`Pseudonymizer` stores a stateful mapping between detected spans and opaque tokens and persists it to a local JSON vault. `Pseudonymizer`, `pseudonymize`, and `rehydrate` are exported from `khmer_pii`.

```python
from khmer_pii import Pseudonymizer

vault = Pseudonymizer()
result = vault.pseudonymize("លោក សុខ ដារា ទូរសព្ទ 012 345 678")
vault.save("vault.json")
print(vault.rehydrate(result.text))
```

### `Pseudonymizer`

Methods and attributes:

- `pseudonymize(text, profile="khmer", entities=None, english_analyzer=None) -> EngineResult`
  - Detects spans with `analyze()` using the given profile, entity filter, and optional English analyzer.
  - Resolves overlapping spans with the same union rules as default redaction, so overlapping or containing spans collapse to one token.
  - Replaces each resolved span with a token and returns an `EngineResult`. Each `OperatorResult` has `entity_type`, `text` set to the token, `operator="pseudonymize"`, `score`, and `start`/`end` offsets into the pseudonymized output.
  - Non-string text raises `TypeError`; blank text returns `EngineResult(text=text, items=[])`. Supports all detected entity types, including `DATE_OF_BIRTH`.
- `pseudonymize_results(text, results) -> EngineResult`
  - Replaces already-detected spans in `text` with tokens without calling `analyze()`. Uses the same span resolution as `pseudonymize()`. Validates results with the same span rules as `redact_results()` and raises `ValueError` before mutating the vault. Non-string text raises `TypeError`.
- `rehydrate(text) -> str`
  - Restores known tokens in one pass, longest token first, and returns the original text. Unknown token-shaped strings are left unchanged. If the vault is empty or `text` is empty, returns `text` unchanged. Non-string text raises `TypeError`.
- `save(path)`
  - Accepts `str` or a path-like object.
  - Validates vault state before writing: token keys must match `<ENTITY_TYPE_xxxxxxxx>` with `ENTITY_TYPE` matching `^[A-Z][A-Z0-9_]*$` and eight lowercase hex digits, the token prefix must equal `entity_type`, values must be non-empty non-whitespace strings, and duplicate tokens, duplicate `(entity_type, value)` mappings, or inconsistent internal maps raise `ValueError` without touching an existing target.
  - Serializes the JSON payload and rejects payloads larger than `MAX_VAULT_BYTES` (16 MiB, 16,777,216 bytes, defined in `khmer_pii.pseudonym`) with `ValueError` before writing, leaving any existing vault untouched and creating no temp file.
  - Writes UTF-8 JSON atomically through a same-directory temporary file created with `O_EXCL` and `O_NOFOLLOW` when available, mode `0600`. It fsyncs the temp file, calls `os.replace`, and fsyncs the parent directory. Overwrites an existing file atomically and keeps `0600`. The parent directory must already exist; `OSError` propagates. A failed save cleans up the temporary file and leaves an existing vault unchanged.
  - The vault has no lock. Use a single writer per vault; CLI `pseudonymize` performs `load`-modify-`save` without locking.
- `Pseudonymizer.load(path)` (class method)
  - Accepts `str` or a path-like object. Raises `FileNotFoundError` for a missing file.
  - Rejects files larger than `MAX_VAULT_BYTES` (16 MiB, 16,777,216 bytes, defined in `khmer_pii.pseudonym`) with `ValueError` before parsing where the file size is known.
  - Validates UTF-8 JSON and the vault schema. It raises `ValueError` for invalid UTF-8 or JSON, duplicate JSON keys, a non-object top level, a missing, non-integer, boolean, or unsupported `version`, a non-object `tokens` mapping, non-object or incomplete token entries, token keys that do not match `<ENTITY_TYPE_xxxxxxxx>` with eight lowercase hex digits (including arbitrary or newline keys), entity_type values that do not match `^[A-Z][A-Z0-9_]*$` or do not match the token prefix, empty, whitespace-only, or non-string `entity_type` or `value`, duplicate tokens, or one `(entity_type, value)` mapped to multiple tokens.
  - Rebuilds both directions of the mapping. Loading does not change file permissions.
- `mapping` property: a read-only snapshot mapping each token to `(entity_type, value)`.
- `items()`: returns a list of `(token, entity_type, value)` triples.
- `len(vault)`: number of tokens in the vault.

Module-level helpers:

- `pseudonymize(text, vault, profile="khmer", entities=None, english_analyzer=None) -> EngineResult` delegates to `vault.pseudonymize(...)`.
- `rehydrate(text, vault) -> str` delegates to `vault.rehydrate(...)`.
- Both raise `TypeError` if `vault` is not a `Pseudonymizer`.

### Tokens and vault schema

Vault tokens use the format `<ENTITY_TYPE_xxxxxxxx>`, with `ENTITY_TYPE` matching `^[A-Z][A-Z0-9_]*$` and `xxxxxxxx` eight lowercase hex digits from `secrets.token_hex(4)`, for example `<PERSON_3fa9c1d2>`. The token prefix must equal the entry's `entity_type`, and values must be non-empty non-whitespace strings. Token generation retries when a candidate token already exists in the vault or appears literally in the input text. The same `(entity_type, value)` reuses the same token for the life of the vault. The same value under a different entity type gets a separate token.

The vault JSON format is:

```json
{
  "version": 1,
  "tokens": {
    "<PERSON_3fa9c1d2>": {"entity_type": "PERSON", "value": "សុខ ដារា"}
  }
}
```

### Vault security

- The vault file contains original PII in plaintext. Anyone with the vault file can rehydrate every token.
- Tokens are opaque to a reader without the vault, but they are not encrypted and are not a secrecy primitive.
- Tokens reveal the entity type by design and repeat for repeated values, so repeated values are linkable within a vault's corpus.
- Vault validation rejects malformed entries and files over 16 MiB, and file writes use `0600`, but the vault is not encrypted and has no access control or write lock. Protect the file with filesystem permissions and use one writer per vault.
- The library makes no network calls for pseudonymization or rehydration.
- Do not send the vault with prompts, paste it into a model, or commit it to git. Protect the vault like the original data.
- `redact` and the demo remain one-way and never read or write vault files.

## Exported names

Public names exported from `khmer_pii`:

- `analyze(text, profile="khmer", entities=None, english_analyzer=None)` returns a list of `RecognizerResult` objects.
- `redact(text, profile="khmer", entities=None, operators=None, english_analyzer=None)` returns an `EngineResult`.
- `Pseudonymizer()` with the methods described under "Pseudonymization and rehydration".
- `pseudonymize(text, vault, profile="khmer", entities=None, english_analyzer=None)` returns an `EngineResult`; `vault` must be a `Pseudonymizer`.
- `rehydrate(text, vault)` returns the restored string; `vault` must be a `Pseudonymizer`.
- `get_recognizers(profile="khmer")` returns the pack's recognizers for `khmer` or `english`, including the date-of-birth recognizer in both. It raises `ValueError` for `bilingual` and does not include the email recognizer or the optional spaCy recognizer.
- `build_analyzer(profile="khmer", spacy_model=None)` returns an `AnalyzerEngine` for `khmer` or `english`. It raises `ValueError` for `bilingual`.
- `build_bilingual_analyzer(english_analyzer=None)` returns a `BilingualAnalyzer`.
- `BilingualAnalyzer(english_analyzer=None, khmer_analyzer=None)` with `.analyze(text, entities=None)`.
- `build_latin_view(text)` returns a same-length string with Khmer-script characters replaced by spaces. The bilingual profile uses it before English NER.
- `RecognizerResult`, `AnalysisExplanation`, `OperatorConfig`, `OperatorResult`, and `EngineResult`.

## Optional English model

`en_core_web_sm` is the model named in the optional setup examples. It is not a runtime dependency, and the model version must match your spaCy version.

Install spaCy through the extra:

```bash
pip install "khmer-pii[english]"
```

With a pip-based environment:

```bash
python -m spacy download en_core_web_sm
```

With `uv`:

```bash
uv add "khmer-pii[english]"
uv pip install "en-core-web-sm @ https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl"
```

Pass the installed package name or a local model path as `--spacy-model en_core_web_sm` to `detect`, `redact`, or `eval`, or as `spacy_model="en_core_web_sm"` to `build_analyzer("english", spacy_model=...)`. A missing spaCy package or model is a setup error: the CLI exits 2 with a clean message, and `SpacyNerRecognizer` raises `RuntimeError`.
