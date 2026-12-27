# CLI reference

The `khmer-pii` command has four subcommands: `detect`, `redact`, `demo`, and `eval`.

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

`redact` writes the redacted text to stdout with no added newline, or to `--out PATH` (creating parent directories). CRLF and lone CR line endings are preserved. `--style` selects:

- `placeholder` (default): replace each span with `<ENTITY_TYPE>`, or with `--placeholder TEXT` for every entity.
- `redact`: remove detected spans.
- `mask`: replace each character in a detected span with `*`, preserving length.

Both commands accept `--profile {khmer,english,bilingual}` and `--spacy-model MODEL` (package name or model path). Exit codes are 0 for success, 1 for read, write, or analysis errors, and 2 for profile or model setup errors, including an unknown `--profile` or a missing spaCy model. Without `--spacy-model`, the `english` and `bilingual` profiles warn on stderr that English PERSON recall is limited and use a blank engine.

Example with the optional model:

```bash
khmer-pii redact sample.txt --profile bilingual --spacy-model en_core_web_sm
```

## demo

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

## eval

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
