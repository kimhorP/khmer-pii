# Khmer PII

Presidio-compatible recognizers for Khmer text: phone numbers, national IDs, bank accounts, passports, addresses, and a lexicon baseline for person names.

**Status:** v1. The Khmer recognizer pack and eval CLI are implemented; APIs may change before 1.0.

## The problem

Microsoft Presidio is English-centric. It registers no Khmer recognizers, so `analyze(language="km")` fails, and running its English NER over Khmer text produces high-confidence noise: company names tagged as persons, honorifics tagged as locations, and gender labels tagged as persons. The built-in recognizers also miss Cambodian national IDs, bank accounts, passports, and addresses entirely.

Khmer adds its own difficulties: no spaces between words, Khmer digits (០ to ៩), local phone formats, administrative-unit addresses, and person names that need a lexicon or a model rather than a regex.

## How it works

1. Normalize Khmer digits to ASCII while preserving offsets.
2. Run structured recognizers: phone, national ID, bank account, passport, and address.
3. Run a lexicon and honorific baseline for person names, with its limits documented.
4. Return Presidio `RecognizerResult` objects: entity type, span, score, recognizer name, and language.
5. Expose a Khmer profile that does not run the English NER, and an English profile that composes with stock Presidio recognizers.
6. Evaluate against a fixture set with gold labels and hard negatives, and publish recall and precision per entity type.

```mermaid
flowchart LR
  A[Khmer text] --> B[Normalize digits]
  B --> C[Structured recognizers]
  B --> D[Name lexicon baseline]
  C --> E[RecognizerResult list]
  D --> E
  E --> F[Eval CLI: recall and precision]
```

## Scope

**In**
- Presidio-compatible recognizers for Khmer phone numbers, national IDs, bank accounts, passports, and addresses.
- Khmer digit normalization.
- A lexicon and honorific baseline for Khmer person names.
- A Khmer analysis profile that excludes English NER.
- A fixture set with gold labels, hard negatives, and an eval CLI.
- Python 3.12+, `uv`, `ruff`, `pytest`.

**Out (for now)**
- Redaction, anonymization, or rehydration. Those belong to `redact-then-ask`.
- OCR, file extraction, model calls, or a UI.
- A trained Khmer NER model in v1. The lexicon baseline is the starting point.
- Perfect recall or any guarantee of complete detection.
- Languages beyond Khmer and English.

## Planned stack

- Python 3.12+ with `uv`, `ruff`, `pytest`.
- `presidio-analyzer` for the recognizer interface and result types.
- Python's `re` module and a small lexicon data file for the recognizers.
- A CLI that runs the fixtures and prints per-type recall and precision.
