# Khmer PII

Presidio-compatible PII detection and redaction for Khmer text: phone numbers, national IDs, bank accounts, passports, addresses, Khmer-script person names, and email addresses. It includes a model-free `khmer` profile, `english` and `bilingual` profiles that can use an optional spaCy English model, a CLI, and a local browser demo.

**Status:** 0.1.0. APIs may change before 1.0.

## Why this exists

Microsoft Presidio ships no Khmer recognizers, so `analyze(language="km")` fails and running English NER directly on Khmer text produces high-confidence noise. Khmer also has no spaces between words, uses Khmer digits (`០` to `៩`), local phone formats, administrative-unit addresses, and person names that need a lexicon or a model.

`khmer-pii` adds Khmer-specific recognizers behind Presidio's interfaces, plus redaction built on `presidio-anonymizer`.

```text
text -> normalize Khmer digits and joiners (offsets preserved)
     -> structured recognizers + name lexicon / optional English analyzer
     -> resolve overlaps -> RecognizerResult list -> redact() -> EngineResult
```

## Install

```bash
pip install khmer-pii
```

Or with `uv`:

```bash
uv add khmer-pii
```

Python 3.9 or newer is required (tested on 3.9, 3.12, and 3.13). Runtime dependencies are `presidio-analyzer`, `presidio-anonymizer`, `phonenumbers`, and `spacy`. The English spaCy model is optional and is not installed by a plain install. See Optional English model below.

## Quickstart

### Detect

```python
from khmer_pii import analyze

text = "លោក សុខ ដារា ទូរសព្ទ 012 345 678"
for result in analyze(text):
    print(
        result.entity_type, result.start, result.end, result.score, text[result.start : result.end]
    )
```

Output:

```text
PERSON 4 12 0.7 សុខ ដារា
PHONE_NUMBER 21 32 0.85 012 345 678
```

`analyze()` returns a list of Presidio `RecognizerResult` objects sorted by `start`. Each result has `entity_type`, `start`, `end`, `score`, and `recognition_metadata`. Offsets are Python string indices into the original text; Khmer digits and zero-width spaces are normalized internally without changing offsets.

Metadata includes `recognizer_name`, `language`, `matched_text`, `normalized_value`, `context_hit`, and `conflict_hit`. Recognizers may add fields such as `competing_types`, `overlaps`, `validated`, and person context fields. When spans merge into a union, fields that described a shorter span (`matched_text`, `normalized_value`) can be absent; `competing_types` records other entity types on the same span and `overlaps` records different-type overlapping spans. Scores are heuristic, not calibrated probabilities.

### Redact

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

Custom operators:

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

## Profiles

| Profile | What runs | Optional model |
| --- | --- | --- |
| `khmer` (default) | Khmer structured recognizers (phone, national ID, bank account, passport, address), the Khmer person lexicon and honorific baseline, and Presidio's email recognizer. No English NER. | None. Model-free. |
| `english` | The pack's structured recognizers plus stock Presidio English recognizers. | `en_core_web_sm` is needed for English NER. Without it, a blank engine runs and model-backed NER is unavailable. |
| `bilingual` | The `khmer` profile plus an optional English analyzer run on a Latin-script view, where Khmer-script characters are replaced with spaces so English NER cannot fire on Khmer text. | `en_core_web_sm` is needed for Latin-script person names. Without an English analyzer, behaves like `khmer`. |

The `khmer` profile misses Latin-script names in mixed documents. Use `bilingual` with a model for mixed Khmer and English text. The `english` profile is noisier because stock Presidio recognizers add false positives; see Evaluation and fixtures below.

### Optional English model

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

### Python API

Public names exported from `khmer_pii`:

- `analyze(text, profile="khmer", entities=None, english_analyzer=None)` returns a list of Presidio `RecognizerResult` objects.
- `redact(text, profile="khmer", entities=None, operators=None, english_analyzer=None)` returns a Presidio `EngineResult`.
- `get_recognizers(profile="khmer")` returns the pack's recognizers for `khmer` (including the person baseline) or `english` (structured recognizers only). It raises `ValueError` for `bilingual` and does not include Presidio's stock recognizers or email recognizer.
- `build_analyzer(profile="khmer", nlp_engine=None)` returns a Presidio `AnalyzerEngine` for `khmer` or `english`. Pass a Presidio NLP engine (for example `SpacyNlpEngine` with an English model) to enable model-backed English NER. It raises `ValueError` for `bilingual`.
- `build_bilingual_analyzer(english_analyzer=None)` returns a `BilingualAnalyzer`.
- `BilingualAnalyzer(english_analyzer=None, khmer_analyzer=None)` with `.analyze(text, entities=None)`.
- `build_latin_view(text)` returns a same-length string with Khmer-script characters replaced by spaces. The bilingual profile uses it before English NER.

`analyze()` and `redact()` build a blank spaCy engine for `profile="english"`, so they do not run model-backed English NER. For English NER in Python, pass an English `AnalyzerEngine` as `english_analyzer` with `profile="bilingual"`, or call `build_analyzer("english", nlp_engine=SpacyNlpEngine(...))` and analyze with `language="en"`. The CLI handles `--spacy-model` for all three profiles.

## Entity types

| Entity type | Recognizer | Notes |
| --- | --- | --- |
| `PHONE_NUMBER` | Khmer phone recognizer; stock Presidio phone recognizer in `english` | Cambodian and `+855` formats with Khmer or ASCII digits, spaces, hyphens, dots, slashes, two-digit chunks, and parentheses. |
| `KH_NATIONAL_ID` | Khmer national ID recognizer | 9 or 10 digits, grouped or ungrouped. No checksum validation. |
| `KH_BANK_ACCOUNT` | Khmer bank account recognizer | 8 to 16 digits, grouped or ungrouped, context-assisted. No checksum validation. |
| `KH_PASSPORT` | Khmer passport recognizer | One letter plus 7 digits, case-insensitive. No checksum validation. |
| `ADDRESS` | Khmer address recognizer | Street and administrative-unit keywords. Long unsegmented prose can over-capture. |
| `PERSON` | Khmer lexicon and honorific baseline; English NER in `english`/`bilingual` with a model | Khmer names require a lexicon family name followed by given names. Latin-script names need a spaCy model. |
| `EMAIL_ADDRESS` | Presidio `EmailRecognizer` | Regex email detection. |

The `english` profile also emits stock Presidio entity types such as `DATE_TIME`, `LOCATION`, `NRP`, `ORGANIZATION`, `UK_NHS`, `URL`, `US_BANK_NUMBER`, and `US_DRIVER_LICENSE`. Those labels are not part of the Khmer pack.

## CLI

The `khmer-pii` command has four subcommands: `detect`, `redact`, `demo`, and `eval`.

Write this synthetic line to `sample.txt`:

```text
លោក សុខ ដារា ទូរសព្ទ 012 345 678
```

### detect and redact

```bash
khmer-pii detect sample.txt
```

```text
PERSON	4	12	0.70	សុខ ដារា
PHONE_NUMBER	21	32	0.85	012 345 678
```

`detect` prints tab-separated `type`, `start`, `end`, `score`, and `value`. With `--json`, it prints one JSON object per line with `type`, `start`, `end`, `value`, `score`, `recognizer`, and `language`. If nothing is detected, it prints nothing and exits 0.

```bash
khmer-pii redact sample.txt
# លោក <PERSON> ទូរសព្ទ <PHONE_NUMBER>

khmer-pii redact sample.txt --style mask
# លោក ******** ទូរសព្ទ ***********

khmer-pii redact sample.txt --style redact
# deletes each matched span; surrounding spaces remain

khmer-pii redact sample.txt --placeholder "[PII]"
# លោក [PII] ទូរសព្ទ [PII]

khmer-pii redact sample.txt --out redacted.txt
```

`redact` writes the redacted text to stdout with no added newline, or to `--out PATH` (creating parent directories). CRLF and lone CR line endings are preserved. `--style` selects:

- `placeholder` (default): replace each span with `<ENTITY_TYPE>`, or with `--placeholder TEXT` for every entity.
- `redact`: remove detected spans.
- `mask`: replace each character in a detected span with `*`, preserving length.

Both commands accept `--profile {khmer,english,bilingual}` and `--spacy-model MODEL` (package name or model path). Exit codes are 0 for success, 1 for read, write, or analysis errors, and 2 for profile or model setup errors, including an unknown `--profile` or a missing spaCy model. Without `--spacy-model`, the `english` and `bilingual` profiles warn on stderr that English PERSON recall is limited and use a blank engine.

Example with the optional model:

```bash
khmer-pii redact sample.txt --profile bilingual --spacy-model en_core_web_sm
```

### demo

```bash
khmer-pii demo
# khmer-pii demo: http://127.0.0.1:8000/
# Press Ctrl+C to stop.
```

Starts a local browser demo on `127.0.0.1:8000` and opens the default browser. Use `--port PORT` (0 chooses a free port and prints the chosen URL) and `--no-browser` to skip opening a browser. Stop the server with Ctrl+C.

The page is a single self-contained HTML file with inline CSS and JavaScript and no external assets, so it works offline. It includes a text area, profile and style selects, an optional placeholder input, a redacted output box with copy button, and a detection list. Pasted content is rendered with `textContent` and `value`, never `innerHTML`. The demo does not load an optional spaCy model; `english` and `bilingual` choices use a blank engine and display a warning that Latin-script person names need the model.

Security properties:

- Binds `127.0.0.1` only. There is no authentication; do not expose it beyond loopback.
- Does not log, store, or send pasted text anywhere.
- Requires `Content-Type: application/json` for API requests and validates `Host` and `Origin`.
- Sends `Content-Security-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, and `Cache-Control: no-store`.
- Caps request body (1,000,000 bytes), text (1,000,000 characters), placeholder (256 characters), and response (4 MiB); limits requests to 8 concurrent connections with a JSON 503 response, and uses a 10 second request timeout.
- Returns JSON errors for bad input, unknown profiles or styles, and unsupported methods.

The page uses two endpoints:

- `GET /` serves the demo page.
- `POST /api/redact` accepts `{"text": "...", "profile": "khmer", "style": "placeholder", "placeholder": "[PII]"}` and returns `{"text": "...", "items": [{"type": "PERSON", "value": "...", "start": 4, "end": 12, "score": 0.7}]}`. Item `value`, `start`, and `end` refer to the original text and the detected span. Items contain detected PII by design.

Example request:

```bash
curl -s http://127.0.0.1:8000/api/redact \
  -H "Content-Type: application/json" \
  -d '{"text": "លោក សុខ ដារា ទូរសព្ទ 012 345 678"}'
```

### eval

```bash
khmer-pii eval fixtures
khmer-pii eval fixtures --profile bilingual --spacy-model en_core_web_sm --out report.json
```

`eval FIXTURES_DIR` scores detection against a fixture directory and prints per-type and overall precision, recall, and F1. It accepts the same `--profile` and `--spacy-model` options. `--out PATH` writes the full JSON report (summary, per-type, per-group, negative fixtures, confusion matrix, partial overlaps, and missed gold) and creates parent directories.

A fixture directory must contain:

- `gold.jsonl` with one JSON object per non-empty line: `{"fixture": "km/01_contract.txt", "type": "KH_NATIONAL_ID", "start": 58, "end": 67, "value": "០២៣៤៥៦៧៨៩"}`. `start` and `end` are Python character offsets into the decoded UTF-8 file, `value` must equal `text[start:end]`, and spans use `[start, end)`.
- UTF-8 text files under `km/`, `mixed/`, `en/`, or `negative/`. Every file under those directories is scored; each fixture must live in one of those groups.
- No gold labels for files under `negative/`. Gold spans of different types must not overlap. Every fixture named in `gold.jsonl` must exist.

Scoring is exact match: a prediction counts only when `type`, `start`, and `end` all match. Invalid fixtures exit 1 with a clear error.

The repository includes a synthetic 25-document fixture set in `fixtures/` (73 gold spans) covering Khmer, mixed, English, and negative documents. The wheel does not include fixtures, so installed users must supply their own directory. Files in `fixtures/` and `gold.jsonl` are synthetic; never put real PII in a fixture set or report.

## Evaluation and fixtures

Measured on the 25 synthetic fixtures with exact-match scoring:

| Profile | Model | TP | FP | FN | Precision | Recall | F1 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `khmer` | none | 67 | 0 | 6 | 1.0000 | 0.9178 | 0.9571 |
| `english` | `en_core_web_sm` | 53 | 40 | 20 | 0.5699 | 0.7260 | 0.6386 |
| `bilingual` | `en_core_web_sm` | 71 | 16 | 2 | 0.8161 | 0.9726 | 0.8875 |

The fixtures were written alongside the recognizers, so these are in-sample behavior checks, not production accuracy. In the `khmer` profile, all 6 misses are `PERSON` (5 Latin-script names in mixed documents and 1 Khmer name outside the lexicon or stoplisted). In `english`, stock Presidio recognizers add false positives and claim some IDs and bank accounts. In `bilingual`, Latin-script names are recovered, with stock URL, organization, and location false positives remaining.

Reports and notes:

- [Evaluation notes and per-type tables](https://github.com/kimhorP/khmer-pii/blob/main/docs/eval/README.md)
- [khmer report](https://github.com/kimhorP/khmer-pii/blob/main/docs/eval/khmer.json)
- [english report](https://github.com/kimhorP/khmer-pii/blob/main/docs/eval/english.json)
- [bilingual report](https://github.com/kimhorP/khmer-pii/blob/main/docs/eval/bilingual.json)

## Limitations

- Detection is heuristic, not a trained Khmer NER model. Khmer person names rely on a lexicon and honorific rules, so names outside the lexicon or stoplisted are missed. The `khmer` profile misses all 6 `PERSON` spans in the in-sample evaluation.
- National ID, bank account, and passport detection checks format and context only. There is no checksum validation.
- Address spans in unsegmented Khmer prose can extend past the address to a natural boundary. This is conservative to avoid leaking a tail, but it can over-redact nearby text.
- Scores are heuristic, not calibrated probabilities.
- The built-in blank engines accept up to 5,000,000 characters. The demo caps text at 1,000,000 characters. A loaded spaCy model uses spaCy's own text length limit and can reject longer input with a clean error.
- The `english` profile has high false-positive counts from stock Presidio recognizers. `bilingual` is the better choice for mixed text, and it still has some stock NER false positives.
- Redaction only covers spans the analyzer finds. Recall limits apply to redacted output, so review redacted text before sharing.
- Mixed operators over overlapping different-type spans follow the union and strictest-operator rules above. Ambiguous equal-rank or `custom` overlaps raise `ValueError` instead of guessing.
- Detection output contains detected values by design: `analyze()` metadata, `detect` output, demo detection items, and eval reports include the original detected or gold text. Do not treat them as redacted output.
- The demo is local-only, has no authentication, and is not intended for use beyond `127.0.0.1`.
- Out of scope for 0.1.0: rehydration or reversible pseudonymization, OCR, file extraction, model calls, a trained Khmer NER model, multi-user sessions, and languages beyond Khmer and English.

## Development

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

CI runs lint, format check, and tests on Python 3.9, 3.12, and 3.13.

## License

MIT. See [LICENSE](https://github.com/kimhorP/khmer-pii/blob/main/LICENSE).
