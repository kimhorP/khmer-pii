# khmer-pii

Redact or pseudonymize Khmer and mixed-script PII before text reaches an LLM or agent.

`khmer-pii` detects Cambodian phone numbers, national IDs, bank accounts, passports, addresses, Khmer-script person names, email addresses, and labeled dates of birth, then removes or replaces them locally before text is sent to a model or agent. It is a self-contained Python library and CLI with Khmer-specific recognizers, a small analyzer core, a native redaction engine, and reversible pseudonymization backed by a local vault. It does not call a model or agent itself. The base install depends only on `phonenumbers`; English spaCy NER is optional.

Khmer has no spaces between words, uses Khmer digits (`០` to `៩`), local phone formats, administrative-unit addresses, and person names that need a lexicon or a model. Stock English PII tools have no Khmer recognizers, and running English NER directly on Khmer text produces high-confidence noise.

## Pipeline before an LLM or agent call

```text
input text
  -> detect PII (analyze or khmer-pii detect)
  -> redact (one-way) or pseudonymize (save local vault)
  -> send sanitized text to an LLM or agent
  -> optionally rehydrate the response from the vault
```

- Use `redact()` for one-way redaction before a prompt. The original spans are not present in the output and cannot be restored.
- Use `Pseudonymizer` when model or agent output should be restored. Pseudonymize before the prompt, keep the vault local, then call `rehydrate()` on the response. The vault contains plaintext PII and must never be sent to the model or committed to git.

Detection, redaction, pseudonymization, and rehydration run locally and make no network calls.

## Installation

Python 3.9 or newer is required.

```bash
pip install khmer-pii
```

Or with `uv`:

```bash
uv add khmer-pii
```

The base install depends only on `phonenumbers`. English spaCy NER is optional through the `english` extra. Install the extra and a spaCy model to use it:

```bash
pip install "khmer-pii[english]"
python -m spacy download en_core_web_sm
```

The extra installs spaCy. The model is separate and is not installed by a plain install or by the extra; see [Python API](https://github.com/kimhorP/khmer-pii/blob/main/docs/api.md#optional-english-model).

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

`analyze()` returns a list of `khmer_pii.RecognizerResult` objects sorted by `start`. Each has `entity_type`, `start`, `end`, `score`, `analysis_explanation`, and `recognition_metadata`. Offsets are Python string indices into the original text; Khmer digits and zero-width spaces are normalized internally without changing offsets. `MAX_TEXT_LENGTH` (5,000,000 characters) is defined in `khmer_pii.analyzer` and re-exported from `khmer_pii.profiles`. `analyze()`, `BilingualAnalyzer.analyze()`, and `AnalyzerEngine.analyze()` (including analyzers returned by `build_analyzer()`) reject longer text with `ValueError` containing `exceeds maximum`; the exact limit is allowed, and non-string text raises `TypeError`. `redact()` and `Pseudonymizer.pseudonymize()` inherit the check through `analyze()`. Direct calls to individual recognizer `.analyze()` methods are not capped.

### Redact before an LLM or agent call

Use `redact()` for one-way redaction before sending text to a model or agent.

```python
from khmer_pii import redact

text = "លោក សុខ ដារា ទូរសព្ទ 012 345 678"
result = redact(text)
print(result.text)
# លោក <PERSON> ទូរសព្ទ <PHONE_NUMBER>
```

Send `result.text` to your model or agent; the original spans are gone and cannot be restored. `redact()` returns a `khmer_pii.EngineResult`: `.text` is the redacted string and `.items` are `khmer_pii.OperatorResult` objects. With `operators=None`, each span is replaced with `<ENTITY_TYPE>`. Pass `khmer_pii.OperatorConfig` values for custom behavior, and use `entities` to filter detection. The redaction operators are `replace`, `redact`, `mask`, `keep`, and `custom`. `AnalysisExplanation` and `OperatorConfig` are also exported from `khmer_pii`.

### Pseudonymize before a prompt and rehydrate the response

Use `Pseudonymizer` when you need to restore model or agent output after the call.

```python
from khmer_pii import Pseudonymizer

vault = Pseudonymizer()
prompt = vault.pseudonymize("លោក សុខ ដារា ទូរសព្ទ 012 345 678")
print(prompt.text)
# លោក <PERSON_...> ទូរសព្ទ <PHONE_NUMBER_...>

vault.save("vault.json")

# Send prompt.text to your LLM or agent, then restore tokens in its response.
response = f"{prompt.text} បានទទួល។"
print(vault.rehydrate(response))
# លោក សុខ ដារា ទូរសព្ទ 012 345 678 បានទទួល។
```

Vault tokens must match `<ENTITY_TYPE_xxxxxxxx>`: `ENTITY_TYPE` is an uppercase identifier matching `^[A-Z][A-Z0-9_]*$` and `xxxxxxxx` is eight lowercase hex digits, for example `<PERSON_3fa9c1d2>`. The token prefix must match the entry's `entity_type`. The same `(entity_type, value)` gets the same token for the life of the vault; the same value under a different entity type gets a separate token. `vault.rehydrate(text)` restores known tokens in one pass and leaves unknown token-shaped strings unchanged. `prompt.items` are `OperatorResult` objects with `operator="pseudonymize"` and offsets into the pseudonymized text.

`vault.save(path)` validates the vault state and rejects serialized payloads larger than `MAX_VAULT_BYTES` (16 MiB, 16,777,216 bytes) with `ValueError` before writing, leaving an existing vault untouched and creating no temp file. It then creates a same-directory temp file with exclusive create and no-follow flags when available, mode `0600`, fsyncs the file, atomically replaces the target, and fsyncs the parent directory; a failed save cleans up the temp file and leaves an existing vault unchanged. The parent directory must exist. `Pseudonymizer.load(path)` also rejects files larger than `MAX_VAULT_BYTES`, invalid UTF-8 or JSON, unsupported or malformed versions, token keys that do not match `<ENTITY_TYPE_xxxxxxxx>` (including arbitrary or newline keys), mismatched entity types, empty or whitespace-only values, duplicate keys or tokens, and duplicate `(entity_type, value)` mappings, raising `ValueError` for malformed content and `FileNotFoundError` when the file is missing. The vault has no lock; use a single writer per vault because CLI `pseudonymize` performs a load-modify-save cycle without locking. Vault JSON schema:

```json
{
  "version": 1,
  "tokens": {
    "<PERSON_3fa9c1d2>": {"entity_type": "PERSON", "value": "សុខ ដារា"}
  }
}
```

**Vault security:** the vault stores the original PII in plaintext. Anyone with the vault file can rehydrate every token. Tokens are opaque without the vault, but they are not encrypted and are not a secrecy primitive; they reveal the entity type by design, and repeated values map to the same token so they are linkable within a vault's corpus. Do not send the vault with prompts, paste it into a model, or commit it to git. Protect the vault like the original data. The library makes no network calls for pseudonymization or rehydration. `redact` and the demo remain one-way and never read or write vault files.

`Pseudonymizer`, `pseudonymize`, and `rehydrate` are exported from `khmer_pii`. See [Python API](https://github.com/kimhorP/khmer-pii/blob/main/docs/api.md) for result metadata, signatures, the pseudonymization API, operator and parameter rules, overlap rules, and the exported names.

## Local demo

Run the built-in local browser demo:

```bash
khmer-pii demo
```

It serves `http://127.0.0.1:8000/` and opens your browser. Use `--port PORT` to choose another port (`--port 0` picks a free port and prints the chosen URL) and `--no-browser` to skip opening a browser. Press Ctrl+C to stop.

The demo runs the `khmer`, `english`, and model-free `bilingual` profiles with the `placeholder`, `redact`, and `mask` styles. It is one-way and never reads or writes a vault. It binds `127.0.0.1` only, has no authentication, and does not log or send pasted text anywhere. Do not expose it beyond loopback. See the [CLI reference](https://github.com/kimhorP/khmer-pii/blob/main/docs/cli.md) for demo endpoints and security properties.

## Analyzer builder

`build_analyzer(profile="khmer", spacy_model=None)` returns an `AnalyzerEngine` for the `khmer` or `english` profile. The `bilingual` profile raises `ValueError` pointing to `build_bilingual_analyzer()`. The `spacy_model` argument enables optional spaCy English NER in the `english` profile and requires the `[english]` extra and an installed model.

`analyze()` and `redact()` do not load a spaCy model. For model-backed English NER in Python, pass an English analyzer built with `build_analyzer("english", spacy_model="en_core_web_sm")` as `english_analyzer` with `profile="bilingual"`, or call that analyzer directly with `language="en"`.

## Profiles

| Profile | What runs | Optional model |
| --- | --- | --- |
| `khmer` (default) | Khmer structured recognizers (phone, national ID, bank account, passport, address, date of birth), the Khmer person lexicon and honorific baseline, and the native email recognizer. No English NER. | None. Model-free. |
| `english` | The pack's structured recognizers (phone, national ID, bank account, passport, address, date of birth) and native email recognizer, all targeting `en`, plus optional spaCy English NER. | None by default. With `spacy_model`, adds `PERSON`, `LOCATION`, `ORGANIZATION`, `DATE_TIME`, and `NRP`. Requires `khmer-pii[english]` and an installed model. |
| `bilingual` | The `khmer` profile plus an optional English analyzer run on a Latin-script view, where Khmer-script characters are replaced with spaces so English NER cannot fire on Khmer text. | None by default. With an English analyzer built with a model, recovers Latin-script names. Without one, behaves like `khmer`. |

Without a model, `english` detects structured PII and email only: it has no Khmer person recognizer and no English NER, so it emits no `PERSON` spans. Model-backed English NER maps spaCy labels to the pack entity types and drops other labels; see [Python API](https://github.com/kimhorP/khmer-pii/blob/main/docs/api.md#optional-english-model).

The `khmer` profile misses Latin-script names in mixed documents unless they appear in parentheses next to a detected Khmer name or right after a name label such as `Name:` or `ឈ្មោះ...`. Use `bilingual` with a model for mixed Khmer and English text.

## Entity types

| Entity type | Recognizer | Notes |
| --- | --- | --- |
| `PHONE_NUMBER` | Khmer phone recognizer in both `khmer` and `english` | Cambodian and `+855` formats with Khmer or ASCII digits, spaces, hyphens, dots, slashes, two-digit chunks, and parentheses. |
| `KH_NATIONAL_ID` | Khmer national ID recognizer | 9 or 10 digits, grouped or ungrouped; 11 to 16 digits only with a national-ID label nearby. No checksum validation. |
| `KH_BANK_ACCOUNT` | Khmer bank account recognizer | 8 to 16 digits, grouped or ungrouped, context-assisted. No checksum validation. |
| `KH_PASSPORT` | Khmer passport recognizer | One letter plus 7 digits, case-insensitive; 8 digits only with a passport label nearby. No checksum validation. |
| `ADDRESS` | Khmer address recognizer | Street and administrative-unit keywords. Long unsegmented prose can over-capture. |
| `DATE_OF_BIRTH` | Khmer date-of-birth recognizer in both `khmer` and `english` | Labeled numeric dates only. Day-first for ambiguous orders, four-digit years from 1900, not in the future. No bare dates or Khmer month-name dates. Default placeholder `<DATE_OF_BIRTH>`. |
| `PERSON` | Khmer lexicon and honorific baseline in `khmer` (and the Khmer side of `bilingual`); optional spaCy English NER in `english` and `bilingual` | Khmer names require a lexicon family name followed by given names; after an honorific or label, an unknown given name is accepted at a lower score. A Latin transliteration in parentheses next to a detected Khmer name, or a Latin name right after a name label, is detected after checking that the initials match the Khmer name. Other Latin-script names need a spaCy model. |
| `EMAIL_ADDRESS` | Native `KhmerEmailRecognizer` in both `khmer` and `english` | Regex plus structural validation, including RFC 2606 reserved TLDs such as `.example`, `.test`, `.invalid`, and `.localhost`. No public suffix list or network lookup. Local parts use an explicit ASCII character set; adjacent Khmer script or combining marks are not absorbed into the match. |

Date-of-birth detection is label-gated and same-line only. It accepts `dd/mm/yyyy`, `dd-mm-yyyy`, `dd.mm.yyyy`, and space-separated day-first dates, plus `yyyy-mm-dd`, `yyyy/mm/dd`, `yyyy.mm.dd`, and space-separated year-first dates, with ASCII or Khmer digits. A date is returned only when a DOB label appears on the same line within 40 characters before or 10 characters after it, and a closer issue or expiry label rejects it. Scores are heuristic (`0.75` base). Bare dates and Khmer month-name dates are never returned. ASCII Latin labels require identifier boundaries, so words like `adobo` or `reborn` do not gate a date; Khmer labels use substring matching. Only two-digit day and month values are matched, and labels and dates must be on the same line; single-digit day or month values and cross-line label/date pairs are not detected.

Model-backed spaCy NER can also emit `DATE_TIME`, `LOCATION`, `NRP`, and `ORGANIZATION`. Stock English recognizer types removed in 0.2.0 (`UK_NHS`, `URL`, `US_BANK_NUMBER`, and `US_DRIVER_LICENSE`) are not emitted, and `PHONE_NUMBER` and `EMAIL_ADDRESS` in `english` come from the pack's own recognizers.

## CLI

The `khmer-pii` command prepares Khmer and mixed-script text for an LLM or agent. It has six subcommands: `detect`, `redact`, `pseudonymize`, `rehydrate`, `demo`, and `eval`.

```bash
khmer-pii detect sample.txt
khmer-pii redact sample.txt --style mask
khmer-pii pseudonymize input.txt --vault vault.json --out pseudonymized.txt
khmer-pii rehydrate pseudonymized.txt --vault vault.json
khmer-pii demo
khmer-pii eval fixtures
```

`detect` inspects spans and prints tab-separated `type`, `start`, `end`, `score`, and `value`; its output contains detected PII and should not be sent as sanitized text. `redact` performs one-way redaction before a prompt and supports `--style {placeholder,redact,mask}`, `--placeholder TEXT`, and `--out PATH`. `pseudonymize` replaces detected spans with vault tokens before a prompt, creates or updates the vault, and writes the pseudonymized text to stdout or `--out PATH`; `rehydrate` restores known tokens in model or agent output using an existing vault. `demo` starts a local browser demo on `127.0.0.1:8000`. `eval FIXTURES_DIR` scores detection against a fixture directory.

All `--out` files written by `redact`, `pseudonymize`, `rehydrate`, and `eval` are created atomically with `0600` permissions, creating parent directories and replacing an existing target atomically; redacted, pseudonymized, and rehydrated text preserves exact bytes, including CRLF and lone CR line endings. For `pseudonymize` and `rehydrate`, `--out` resolving to the same path as `--vault` (including through a symlink) exits 2 with `error: --out must not be the same path as --vault` before reading input or writing anything. Input files are capped at 5,000,000 characters; overlength input exits 1 with `error: text is too long for the analyzer (limit 5000000 characters)` and writes no output or vault; `eval` applies the same limit per fixture.

`detect`, `redact`, `pseudonymize`, and `eval` accept `--profile {khmer,english,bilingual}` and `--spacy-model MODEL`. Without `--spacy-model`, the `english` and `bilingual` profiles warn on stderr and run model-free. `rehydrate` has no profile or model options and does not build an analyzer. Exit codes are 0 for success, 1 for read, write, vault, or analysis errors (including overlength input), and 2 for profile or model setup errors or when `--out` resolves to the same path as `--vault`.

See [CLI reference](https://github.com/kimhorP/khmer-pii/blob/main/docs/cli.md) for output formats, flags, demo endpoints and security properties, and the eval fixture format.

## Evaluation

Measured on the 30 synthetic fixtures with exact-match scoring:

| Profile | Model | TP | FP | FN | Precision | Recall | F1 | Status |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `khmer` | none | 83 | 0 | 2 | 1.0000 | 0.9765 | 0.9881 | measured |
| `english` | none | 67 | 0 | 18 | 1.0000 | 0.7882 | 0.8816 | measured |
| `english` | `en_core_web_sm` | - | - | - | - | - | - | not re-measured |
| `bilingual` | none | 83 | 0 | 2 | 1.0000 | 0.9765 | 0.9881 | measured |
| `bilingual` | `en_core_web_sm` | - | - | - | - | - | - | not re-measured |

The fixtures were written alongside the recognizers, so these are in-sample behavior checks, not production accuracy. The model-free reports are in `docs/eval/khmer.json`, `docs/eval/english.json`, and `docs/eval/bilingual.json`. The model-backed `english` and `bilingual` rows with `en_core_web_sm` were not re-measured because the model is not installed in that environment; the old stock numbers are not current.

All seven negative fixtures have zero false positives in every model-free profile, and `DATE_OF_BIRTH` scores 3 of 3 in each model-free profile. In the `khmer` and model-free `bilingual` profiles, both misses are `PERSON` (1 unlabeled Latin-script name in a mixed document and 1 Khmer name outside the lexicon or stoplisted). In the model-free `english` profile, all 18 misses are `PERSON` because it has no Khmer person recognizer and no English NER; all structured PII, date-of-birth, and email spans match exactly with no false positives.

## Limitations

- Detection is heuristic, not a trained Khmer NER model. Khmer person names rely on a lexicon and honorific or label rules; one unknown given name can be recovered after an honorific or label, but bare names and multi-token unknown names outside the lexicon are missed. Latin-script names outside paired or labeled contexts need a spaCy model.
- The model-free `english` profile does not emit `PERSON` spans: it has no Khmer person recognizer and no English NER. Model-backed English NER requires the `[english]` extra and a spaCy model, and maps only `PERSON`, `LOCATION`, `ORGANIZATION`, `DATE_TIME`, and `NRP`.
- National ID, bank account, and passport detection checks format and context only. There is no checksum validation. National IDs longer than 10 digits and passports with 8 digits are only detected when the matching label is in the surrounding context.
- Date-of-birth detection is label-gated and same-line only: it requires a numeric date with a DOB label within the context window on the same line, rejects dates outranked by a nearer issue or expiry label, and does not detect bare dates, Khmer month-name dates, future dates, or years before 1900. Only two-digit days and months are matched; single-digit day or month values and cross-line label/date pairs are not detected. ASCII Latin labels require identifier boundaries, so words like `adobo` or `reborn` do not gate a date; Khmer labels use substring matching. Scores are heuristic (`0.75` base).
- `analyze()`, `BilingualAnalyzer.analyze()`, `AnalyzerEngine.analyze()`, `redact()`, and `Pseudonymizer.pseudonymize()` reject text longer than `MAX_TEXT_LENGTH` (5,000,000 characters) with `ValueError` containing `exceeds maximum`; direct recognizer `.analyze()` calls are not capped. CLI commands (including `eval`) reject overlength input with exit 1 and a clean error.
- Results passed to `redact_results()`, `redact_analyzed()`, or `Pseudonymizer.pseudonymize_results()` must satisfy span validation: `entity_type` matching `^[A-Z][A-Z0-9_]*$`, integer (non-boolean) offsets with `0 <= start < end <= len(text)`, non-whitespace span text, and `recognition_metadata["competing_types"]`, if present and not `None`, a list or tuple of entity type strings matching `^[A-Z][A-Z0-9_]*$`. Malformed results raise `ValueError` before output or vault mutation.
- Employee IDs, insurance numbers, tax IDs, and social-security numbers are not separate entity types; only the formats listed above are detected.
- Address spans in unsegmented Khmer prose can extend past the address to a natural boundary, which can over-redact nearby text.
- Scores are heuristic, not calibrated probabilities.
- Redaction and pseudonymization only cover spans the analyzer finds, so review output before sharing. `redact` and the demo are one-way and never read or write vault files.
- The pseudonymization vault stores original PII in plaintext. Anyone with the vault can rehydrate every token, tokens reveal the entity type and are linkable for repeated values within a vault, and the vault should be protected like the original data and kept out of prompts, model inputs, and git. Vault saving and loading enforce a 16 MiB limit and reject malformed token entries; the vault has no write lock, so use one writer at a time.
- Detection output contains detected values by design (`analyze()` metadata, `detect` output, demo items, and eval reports). Do not treat them as redacted output.
- The demo binds to loopback only, has no authentication, and is not intended for use beyond `127.0.0.1`.
- Out of scope: OCR, file extraction, model calls, a trained Khmer NER model, multi-user sessions, and languages beyond Khmer and English.

## Development

```bash
uv sync --all-extras
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

`uv sync --all-extras` includes the optional `english` extra. A base `uv sync` installs only the runtime dependency and is enough for the model-free tests.

CI runs lint, format check, and tests on Python 3.9, 3.12, and 3.13.

## License

MIT. See [LICENSE](https://github.com/kimhorP/khmer-pii/blob/main/LICENSE).
