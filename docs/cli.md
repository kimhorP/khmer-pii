# CLI reference

Use the `khmer-pii` CLI to prepare Khmer and mixed-script text for an LLM or agent, and to restore model or agent output from the local vault when a round trip is needed.

```text
input text
  -> khmer-pii detect FILE (inspect spans)
  -> khmer-pii redact FILE (one-way) or khmer-pii pseudonymize FILE --vault VAULT
  -> send to an LLM or agent
  -> khmer-pii rehydrate FILE --vault VAULT (only for pseudonymized text)
```

The `khmer-pii` command has six subcommands: `detect`, `redact`, `pseudonymize`, `rehydrate`, `demo`, and `eval`.

All text input files must be UTF-8 and are capped at 5,000,000 characters (`MAX_TEXT_LENGTH`). The CLI rejects files over 20,000,000 bytes before reading them and otherwise checks the decoded character length. Overlength input exits 1 with `error: text is too long for the analyzer (limit 5000000 characters)` and writes no output or vault. `eval` applies the same limit to each fixture file and uses the same clean error.

Write this synthetic line to `sample.txt`:

```text
លោក សុខ ដារា ទូរសព្ទ 012 345 678
```

## detect and redact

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

Use `redact` before an LLM or agent call when one-way redaction is enough. `redact` writes the redacted text to stdout with no added newline, or to `--out PATH` atomically with `0600` permissions (creating parent directories and replacing an existing target atomically). CRLF and lone CR line endings are preserved. `--style` selects:

- `placeholder` (default): replace each span with `<ENTITY_TYPE>`, or with `--placeholder TEXT` for every entity.
- `redact`: remove detected spans.
- `mask`: replace each character in a detected span with `*`, preserving length.

Labeled dates of birth are detected as `DATE_OF_BIRTH` and replaced with `<DATE_OF_BIRTH>` by default. Bare dates without a DOB label on the same line are not detected.

```bash
printf 'DOB: 05/03/1990\n' > dob.txt
khmer-pii detect dob.txt
# DATE_OF_BIRTH	5	15	0.75	05/03/1990
khmer-pii redact dob.txt
# DOB: <DATE_OF_BIRTH>
```

Both commands accept `--profile {khmer,english,bilingual}` and `--spacy-model MODEL` (package name or model path). Exit codes are 0 for success, 1 for read, write, or analysis errors (including overlength input), and 2 for profile or model setup errors, including an unknown `--profile` or a missing spaCy model.

Every `--out` file written by `redact`, `pseudonymize`, `rehydrate`, and `eval` is created atomically with `0600` permissions, creating parent directories and replacing an existing target atomically. Redacted, pseudonymized, and rehydrated outputs preserve exact bytes, including CRLF and lone CR line endings.

Without `--spacy-model`, the `english` and `bilingual` profiles warn on stderr that English PERSON recall is limited and run model-free. The `english` profile still runs the pack's structured and email recognizers. Model-backed English NER requires the optional extra and a model:

```bash
pip install "khmer-pii[english]"
python -m spacy download en_core_web_sm
```

Example with the optional model:

```bash
khmer-pii redact sample.txt --profile bilingual --spacy-model en_core_web_sm
```

## pseudonymize and rehydrate

`pseudonymize` replaces detected spans with tokens from a local vault before a prompt, and `rehydrate` restores known tokens in a model or agent response using the same vault.

```bash
printf 'លោក សុខ ដារា ទូរសព្ទ 012 345 678\n' > input.txt
khmer-pii pseudonymize input.txt --vault vault.json --out pseudonymized.txt
# pseudonymized.txt contains tokens such as <PERSON_...> and <PHONE_NUMBER_...>

khmer-pii rehydrate pseudonymized.txt --vault vault.json
# លោក សុខ ដារា ទូរសព្ទ 012 345 678
```

`pseudonymize PATH --vault VAULT [--profile {khmer,english,bilingual}] [--spacy-model MODEL] [--out PATH]` reads a UTF-8 input file and requires `--vault`. If the vault path exists, it is loaded and validated as a version 1 vault; otherwise a new vault is created. Existing tokens for the same `(entity_type, value)` are reused, and new values extend the vault. The vault is validated before saving and written atomically with `0600` permissions before the pseudonymized text is written. If saving the vault fails, the command exits 1 and writes no output. The vault parent directory must already exist; `--out` creates parent directories. The command accepts the same profile and model options as `detect` and `redact`.

`rehydrate PATH --vault VAULT [--out PATH]` requires an existing valid vault and does not accept profile or model options. It loads the vault, reads the input file, replaces known tokens in one pass, and leaves unknown token-shaped strings unchanged. It does not build an analyzer or import spaCy. Both commands write UTF-8 text to stdout with no added newline, or to `--out PATH` atomically with `0600` permissions, preserving CRLF and lone CR line endings.

For `pseudonymize` and `rehydrate`, if `--out` resolves to the same path as `--vault` (including through a symlink), the command exits 2 with `error: --out must not be the same path as --vault` before reading input, loading or saving the vault, or writing output.

Exit codes for `pseudonymize` are 0 for success, 1 for read, write, vault load or save, or analysis errors (including overlength input), and 2 for profile or model setup errors or when `--out` resolves to the same path as `--vault`. Exit codes for `rehydrate` are 0 for success, 1 for a missing or malformed vault or a read or write error (including overlength input), and 2 when `--out` resolves to the same path as `--vault`.

The vault is UTF-8 JSON with `version: 1` and a `tokens` map from token to `{"entity_type": ..., "value": ...}`. Tokens must match `<ENTITY_TYPE_xxxxxxxx>` where `ENTITY_TYPE` matches `^[A-Z][A-Z0-9_]*$` and `xxxxxxxx` is eight lowercase hex digits; the token prefix must equal `entity_type`, and values must be non-empty and non-whitespace. The same value under the same entity type gets the same token; the same value under a different entity type gets a separate token. `save` validates the vault state and rejects serialized payloads larger than `MAX_VAULT_BYTES` (16 MiB) before writing, leaving any existing vault untouched and creating no temp file. `load` rejects files larger than `MAX_VAULT_BYTES`, invalid UTF-8, JSON, or schema, arbitrary or newline token keys, mismatched entity types, duplicate keys or tokens, and duplicate `(entity_type, value)` mappings with exit 1.

Vault security:

- The vault contains original PII in plaintext. Anyone with the vault file can rehydrate every token.
- Tokens are not encrypted and are not a secrecy primitive; they reveal the entity type by design, and repeated values map to the same token and are linkable within a vault.
- The vault has no write lock; the CLI performs a load-modify-save cycle without locking, so use one writer at a time per vault.
- Do not send the vault with prompts, paste it into a model, or commit it to git. Protect it like the original data.
- The library makes no network calls for pseudonymization or rehydration.
- `redact` and `demo` are one-way and never read or write vault files; `redact` has no `--vault` option.

## demo

```bash
khmer-pii demo
# khmer-pii demo: http://127.0.0.1:8000/
# Press Ctrl+C to stop.
```

Starts a local browser demo on `127.0.0.1:8000` and opens the default browser. Use `--port PORT` (0 chooses a free port and prints the chosen URL) and `--no-browser` to skip opening a browser. Stop the server with Ctrl+C.

The page is a single self-contained HTML file with inline CSS and JavaScript and no external assets, so it works offline. It includes a text area, profile and style selects, an optional placeholder input, a redacted output box with copy button, and a detection list. Pasted content is rendered with `textContent` and `value`, never `innerHTML`. The demo does not load an optional spaCy model; `english` and `bilingual` choices run model-free and display a warning that Latin-script person names need the model.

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

## eval

```bash
khmer-pii eval fixtures
khmer-pii eval fixtures --profile bilingual --spacy-model en_core_web_sm --out report.json
```

`eval FIXTURES_DIR` scores detection against a fixture directory and prints per-type and overall precision, recall, and F1. It accepts the same `--profile` and `--spacy-model` options. `--out PATH` writes the full JSON report (summary, per-type, per-group, negative fixtures, confusion matrix, partial overlaps, and missed gold) atomically with `0600` permissions, creating parent directories and replacing an existing target atomically.

A fixture directory must contain:

- `gold.jsonl` with one JSON object per non-empty line: `{"fixture": "km/01_contract.txt", "type": "KH_NATIONAL_ID", "start": 58, "end": 67, "value": "០២៣៤៥៦៧៨៩"}`. `start` and `end` are Python character offsets into the decoded UTF-8 file, `value` must equal `text[start:end]`, and spans use `[start, end)`.
- UTF-8 text files under `km/`, `mixed/`, `en/`, or `negative/`. Every file under those directories is scored; each fixture must live in one of those groups and must not exceed the 5,000,000-character input limit.
- No gold labels for files under `negative/`. Gold spans of different types must not overlap. Every fixture named in `gold.jsonl` must exist.

Scoring is exact match: a prediction counts only when `type`, `start`, and `end` all match. Invalid fixtures exit 1 with a clear error.

The repository includes a synthetic 30-document fixture set in `fixtures/` (85 gold spans) covering Khmer, mixed, English, and negative documents. The wheel does not include fixtures, so installed users must supply their own directory. Files in `fixtures/` and `gold.jsonl` are synthetic; never put real PII in a fixture set or report.
