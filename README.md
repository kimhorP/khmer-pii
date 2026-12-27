# Khmer PII

Presidio-compatible PII detection and redaction for Khmer text: phone numbers, national IDs, bank accounts, passports, addresses, Khmer-script person names, and email addresses.

## About

Microsoft Presidio ships no Khmer recognizers, so `analyze(language="km")` fails and running English NER directly on Khmer text produces high-confidence noise. Khmer also has no spaces between words, uses Khmer digits (`០` to `៩`), local phone formats, administrative-unit addresses, and person names that need a lexicon or a model.

`khmer-pii` adds Khmer-specific recognizers behind Presidio's interfaces, plus redaction built on `presidio-anonymizer`.

## Installation

Python 3.9 or newer is required.

```bash
pip install khmer-pii
```

Or with `uv`:

```bash
uv add khmer-pii
```

Runtime dependencies are `presidio-analyzer`, `presidio-anonymizer`, `phonenumbers`, and `spacy`. The optional English spaCy model is not installed by a plain install; see [Python API](https://github.com/kimhorP/khmer-pii/blob/main/docs/api.md#optional-english-model).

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

```text
PERSON 4 12 0.7 សុខ ដារា
PHONE_NUMBER 21 32 0.85 012 345 678
```

`analyze()` returns a list of Presidio `RecognizerResult` objects sorted by `start`. Offsets are Python string indices into the original text; Khmer digits and zero-width spaces are normalized internally without changing offsets.

### Redact

```python
from khmer_pii import redact

text = "លោក សុខ ដារា ទូរសព្ទ 012 345 678"
result = redact(text)
print(result.text)
# លោក <PERSON> ទូរសព្ទ <PHONE_NUMBER>
```

`redact()` returns a Presidio `EngineResult`: `.text` is the redacted string and `.items` are Presidio `OperatorResult` objects. With `operators=None`, each span is replaced with `<ENTITY_TYPE>`. Pass Presidio `OperatorConfig` values for custom behavior, and use `entities` to filter detection.

See [Python API](https://github.com/kimhorP/khmer-pii/blob/main/docs/api.md) for result metadata, signatures, custom operators, overlap rules, and the exported names.

## Profiles

| Profile | What runs | Optional model |
| --- | --- | --- |
| `khmer` (default) | Khmer structured recognizers (phone, national ID, bank account, passport, address), the Khmer person lexicon and honorific baseline, and the pack's email recognizer. No English NER. | None. Model-free. |
| `english` | The pack's structured recognizers plus stock Presidio English recognizers. | `en_core_web_sm` is needed for English NER. Without it, a blank engine runs and model-backed NER is unavailable. |
| `bilingual` | The `khmer` profile plus an optional English analyzer run on a Latin-script view, where Khmer-script characters are replaced with spaces so English NER cannot fire on Khmer text. | `en_core_web_sm` is needed for Latin-script person names. Without an English analyzer, behaves like `khmer`. |

The `khmer` profile misses Latin-script names in mixed documents unless they appear in parentheses next to a detected Khmer name or right after a name label such as `Name:` or `ឈ្មោះ...`. Use `bilingual` with a model for mixed Khmer and English text. The `english` profile is noisier because stock Presidio recognizers add false positives.

## Entity types

| Entity type | Recognizer | Notes |
| --- | --- | --- |
| `PHONE_NUMBER` | Khmer phone recognizer; stock Presidio phone recognizer in `english` | Cambodian and `+855` formats with Khmer or ASCII digits, spaces, hyphens, dots, slashes, two-digit chunks, and parentheses. |
| `KH_NATIONAL_ID` | Khmer national ID recognizer | 9 or 10 digits, grouped or ungrouped; 11 to 16 digits only with a national-ID label nearby. No checksum validation. |
| `KH_BANK_ACCOUNT` | Khmer bank account recognizer | 8 to 16 digits, grouped or ungrouped, context-assisted. No checksum validation. |
| `KH_PASSPORT` | Khmer passport recognizer | One letter plus 7 digits, case-insensitive; 8 digits only with a passport label nearby. No checksum validation. |
| `ADDRESS` | Khmer address recognizer | Street and administrative-unit keywords. Long unsegmented prose can over-capture. |
| `PERSON` | Khmer lexicon and honorific baseline; English NER in `english`/`bilingual` with a model | Khmer names require a lexicon family name followed by given names; after an honorific or label, an unknown given name is accepted at a lower score. A Latin transliteration in parentheses next to a detected Khmer name, or a Latin name right after a name label, is detected after checking that the initials match the Khmer name. Other Latin-script names need a spaCy model. |
| `EMAIL_ADDRESS` | `KhmerEmailRecognizer` (Presidio `EmailRecognizer` subclass) | Regex email detection, including RFC 2606 reserved domains such as `.example`. |

The `english` profile also emits stock Presidio entity types such as `DATE_TIME`, `LOCATION`, `NRP`, `ORGANIZATION`, `UK_NHS`, `URL`, `US_BANK_NUMBER`, and `US_DRIVER_LICENSE`. Those labels are not part of the Khmer pack.

## CLI

The `khmer-pii` command has four subcommands: `detect`, `redact`, `demo`, and `eval`.

```bash
khmer-pii detect sample.txt
khmer-pii redact sample.txt --style mask
khmer-pii demo
khmer-pii eval fixtures
```

`detect` prints tab-separated `type`, `start`, `end`, `score`, and `value`. `redact` supports `--style {placeholder,redact,mask}`, `--placeholder TEXT`, and `--out PATH`. `demo` starts a local browser demo on `127.0.0.1:8000`. `eval FIXTURES_DIR` scores detection against a fixture directory.

`detect`, `redact`, and `eval` accept `--profile {khmer,english,bilingual}` and `--spacy-model MODEL`. Exit codes are 0 for success, 1 for read, write, or analysis errors, and 2 for profile or model setup errors.

See [CLI reference](https://github.com/kimhorP/khmer-pii/blob/main/docs/cli.md) for output formats, flags, demo endpoints and security properties, and the eval fixture format.

## Evaluation

Measured on the 25 synthetic fixtures with exact-match scoring:

| Profile | Model | TP | FP | FN | Precision | Recall | F1 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `khmer` | none | 71 | 0 | 2 | 1.0000 | 0.9726 | 0.9861 |
| `english` | `en_core_web_sm` | 53 | 40 | 20 | 0.5699 | 0.7260 | 0.6386 |
| `bilingual` | `en_core_web_sm` | 71 | 16 | 2 | 0.8161 | 0.9726 | 0.8875 |

The fixtures were written alongside the recognizers, so these are in-sample behavior checks, not production accuracy. In the `khmer` profile, both misses are `PERSON` (1 unlabeled Latin-script name in a mixed document and 1 Khmer name outside the lexicon or stoplisted). In `english`, stock Presidio recognizers add false positives and claim some IDs and bank accounts. In `bilingual`, Latin-script names are recovered, with stock URL, organization, and location false positives remaining.

## Limitations

- Detection is heuristic, not a trained Khmer NER model. Khmer person names rely on a lexicon and honorific or label rules; one unknown given name can be recovered after an honorific or label, but bare names and multi-token unknown names outside the lexicon are missed. Latin-script names outside paired or labeled contexts need a spaCy model.
- National ID, bank account, and passport detection checks format and context only. There is no checksum validation. National IDs longer than 10 digits and passports with 8 digits are only detected when the matching label is in the surrounding context.
- Employee IDs, insurance numbers, tax IDs, social-security numbers, and dates of birth are not separate entity types; only the formats listed above are detected.
- Address spans in unsegmented Khmer prose can extend past the address to a natural boundary, which can over-redact nearby text.
- Scores are heuristic, not calibrated probabilities.
- The `english` profile has high false-positive counts from stock Presidio recognizers. `bilingual` is the better choice for mixed text.
- Redaction only covers spans the analyzer finds, so review redacted text before sharing.
- Detection output contains detected values by design (`analyze()` metadata, `detect` output, demo items, and eval reports). Do not treat them as redacted output.
- The demo binds to loopback only, has no authentication, and is not intended for use beyond `127.0.0.1`.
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
