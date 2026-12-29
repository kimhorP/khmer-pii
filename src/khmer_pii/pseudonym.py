"""Reversible pseudonymization backed by a local plaintext vault."""

from __future__ import annotations

import json
import os
import re
import secrets
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Any

from ._fileio import atomic_write_private
from .profiles import analyze
from .redact import _resolve_spans, _validate_results
from .results import EngineResult, OperatorConfig, OperatorResult

VAULT_VERSION = 1
# Upper bound on a vault file accepted by load(). Vaults are local JSON maps of
# tokens to plaintext values; anything this large is rejected before parsing.
MAX_VAULT_BYTES = 16 * 1024 * 1024
_ENTITY_TYPE_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
_TOKEN_KEY_RE = re.compile(r"^<([A-Z][A-Z0-9_]*)_([0-9a-f]{8})>$")
_PSEUDONYMIZE_OPERATORS = {"DEFAULT": OperatorConfig("replace")}


def _validate_vault_entry(token: object, entity_type: object, value: object) -> tuple[str, str]:
    if not isinstance(token, str):
        raise ValueError(  # noqa: TRY004 - vault schema validation errors are ValueErrors
            f"Vault token key {token!r} must match <ENTITY_TYPE_xxxxxxxx> with eight "
            "lowercase hex digits."
        )
    match = _TOKEN_KEY_RE.fullmatch(token)
    if match is None:
        raise ValueError(
            f"Vault token key {token!r} must match <ENTITY_TYPE_xxxxxxxx> with eight "
            "lowercase hex digits."
        )
    if not isinstance(entity_type, str) or _ENTITY_TYPE_RE.fullmatch(entity_type) is None:
        raise ValueError(
            f"Vault entry for token {token!r} has an invalid entity_type; "
            "expected an uppercase identifier matching ^[A-Z][A-Z0-9_]*$."
        )
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Vault entry for token {token!r} has an invalid value.")
    if match.group(1) != entity_type:
        raise ValueError(f"Vault token {token!r} does not match entity_type {entity_type!r}.")
    return entity_type, value


def _validate_vault_entries(entries: list[tuple[object, object, object]]) -> None:
    by_value: set[tuple[str, str]] = set()
    seen_tokens: set[str] = set()
    for token, entity_type, value in entries:
        entity_type, value = _validate_vault_entry(token, entity_type, value)
        key = (entity_type, value)
        if key in by_value:
            raise ValueError(f"Vault maps {key!r} to multiple tokens.")
        if token in seen_tokens:
            raise ValueError(f"Vault contains duplicate token {token!r}.")
        by_value.add(key)
        seen_tokens.add(token)


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Vault JSON contains duplicate key {key!r}.")
        result[key] = value
    return result


class Pseudonymizer:
    """Stateful mapping between detected PII values and opaque tokens.

    The vault contains the original values in plaintext. Anyone with the vault
    can rehydrate every token, so protect the vault itself.
    """

    def __init__(self) -> None:
        self._by_value: dict[tuple[str, str], str] = {}
        self._by_token: dict[str, tuple[str, str]] = {}

    @property
    def mapping(self) -> Mapping[str, tuple[str, str]]:
        """Return a read-only snapshot of the token to (entity_type, value) map."""
        return MappingProxyType(dict(self._by_token))

    def items(self) -> list[tuple[str, str, str]]:
        """Return ``(token, entity_type, value)`` triples for the vault."""
        return [
            (token, entity_type, value) for token, (entity_type, value) in self._by_token.items()
        ]

    def __len__(self) -> int:
        return len(self._by_token)

    def _new_token(self, entity_type: str, text_so_far: str) -> str:
        while True:
            token = f"<{entity_type}_{secrets.token_hex(4)}>"
            if token not in self._by_token and token not in text_so_far:
                return token

    def _token_for(self, entity_type: str, value: str, text_so_far: str) -> str:
        key = (entity_type, value)
        token = self._by_value.get(key)
        if token is not None:
            return token
        token = self._new_token(entity_type, text_so_far)
        self._by_value[key] = token
        self._by_token[token] = key
        return token

    def pseudonymize_results(self, text: str, results: list) -> EngineResult:
        """Replace already-detected spans in ``text`` with vault tokens."""
        if not isinstance(text, str):
            raise TypeError(f"text must be a string, got {type(text).__name__}")

        result_list = list(results)
        _validate_results(text, result_list)
        prepared, _, _ = _resolve_spans(result_list, _PSEUDONYMIZE_OPERATORS)
        parts: list[str] = []
        items: list[OperatorResult] = []
        cursor = 0
        output_length = 0
        for result in sorted(prepared, key=lambda item: (item.start, item.end)):
            unchanged = text[cursor : result.start]
            parts.append(unchanged)
            output_length += len(unchanged)
            span_text = text[result.start : result.end]
            token = self._token_for(result.entity_type, span_text, text)
            item_start = output_length
            parts.append(token)
            output_length += len(token)
            items.append(
                OperatorResult(
                    start=item_start,
                    end=output_length,
                    entity_type=result.entity_type,
                    text=token,
                    operator="pseudonymize",
                    score=float(result.score) if result.score is not None else None,
                )
            )
            cursor = result.end
        parts.append(text[cursor:])
        return EngineResult(text="".join(parts), items=items)

    def pseudonymize(
        self,
        text: str,
        profile: str = "khmer",
        entities: list[str] | None = None,
        english_analyzer=None,
    ) -> EngineResult:
        """Detect PII in ``text`` and replace each span with a vault token."""
        if not isinstance(text, str):
            raise TypeError(f"text must be a string, got {type(text).__name__}")
        results = analyze(
            text,
            profile=profile,
            entities=entities,
            english_analyzer=english_analyzer,
        )
        return self.pseudonymize_results(text, results)

    def rehydrate(self, text: str) -> str:
        """Replace known vault tokens in ``text`` with their original values."""
        if not isinstance(text, str):
            raise TypeError(f"text must be a string, got {type(text).__name__}")
        if not self._by_token or not text:
            return text
        tokens = sorted(self._by_token, key=len, reverse=True)
        pattern = re.compile("|".join(re.escape(token) for token in tokens))
        return pattern.sub(lambda match: self._by_token[match.group(0)][1], text)

    def _validated_entries(self) -> list[tuple[str, str, str]]:
        entries = self.items()
        _validate_vault_entries(entries)
        if len(self._by_value) != len(self._by_token):
            raise ValueError("Vault internal token mappings are inconsistent.")
        for token, (entity_type, value) in self._by_token.items():
            if self._by_value.get((entity_type, value)) != token:
                raise ValueError("Vault internal token mappings are inconsistent.")
        return entries

    def save(self, path: str | os.PathLike[str]) -> None:
        """Write the vault to ``path`` atomically with ``0600`` permissions."""
        entries = self._validated_entries()
        payload = {
            "version": VAULT_VERSION,
            "tokens": {
                token: {"entity_type": entity_type, "value": value}
                for token, entity_type, value in entries
            },
        }
        data = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        if len(data) > MAX_VAULT_BYTES:
            raise ValueError(
                f"Vault payload is {len(data)} bytes, exceeds maximum of {MAX_VAULT_BYTES} bytes."
            )
        atomic_write_private(path, data)

    @classmethod
    def load(cls, path: str | os.PathLike[str]) -> Pseudonymizer:
        """Load and validate a vault written by :meth:`save`."""
        source = Path(path)
        try:
            size = source.stat().st_size
        except OSError:
            size = None
        if size is not None and size > MAX_VAULT_BYTES:
            raise ValueError(
                f"Vault {source} is {size} bytes, exceeds maximum of {MAX_VAULT_BYTES} bytes."
            )
        raw = source.read_bytes()
        if len(raw) > MAX_VAULT_BYTES:
            raise ValueError(
                f"Vault {source} is {len(raw)} bytes, exceeds maximum of {MAX_VAULT_BYTES} bytes."
            )
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(f"Vault {source} is not valid UTF-8: {exc}") from exc
        try:
            payload = json.loads(text, object_pairs_hook=_reject_duplicate_keys)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Vault {source} is not valid JSON: {exc}") from exc

        if not isinstance(payload, dict):
            raise ValueError(  # noqa: TRY004 - vault schema validation errors are ValueErrors
                "Vault data must be a JSON object."
            )
        if "version" not in payload:
            raise ValueError("Vault data is missing the required 'version' field.")
        version = payload["version"]
        if isinstance(version, bool) or not isinstance(version, int):
            raise ValueError(  # noqa: TRY004 - vault schema validation errors are ValueErrors
                "Vault 'version' must be an integer."
            )
        if version != VAULT_VERSION:
            raise ValueError(
                f"Unsupported vault version {version!r}. Supported versions: {VAULT_VERSION}."
            )
        tokens = payload.get("tokens")
        if not isinstance(tokens, dict):
            raise ValueError(  # noqa: TRY004 - vault schema validation errors are ValueErrors
                "Vault 'tokens' must be a JSON object."
            )

        entries: list[tuple[object, object, object]] = []
        for token, entry in tokens.items():
            if not isinstance(entry, dict):
                raise ValueError(  # noqa: TRY004 - vault schema validation errors are ValueErrors
                    f"Vault entry for token {token!r} must be a JSON object."
                )
            if "entity_type" not in entry or "value" not in entry:
                raise ValueError(
                    f"Vault entry for token {token!r} must contain 'entity_type' and 'value'."
                )
            entries.append((token, entry["entity_type"], entry["value"]))
        _validate_vault_entries(entries)

        vault = cls()
        for token, entity_type, value in entries:
            key = (entity_type, value)
            vault._by_value[key] = token
            vault._by_token[token] = key
        return vault


def _require_vault(vault: object) -> Pseudonymizer:
    if not isinstance(vault, Pseudonymizer):
        raise TypeError(f"vault must be a Pseudonymizer, got {type(vault).__name__}")
    return vault


def pseudonymize(
    text: str,
    vault: Pseudonymizer,
    profile: str = "khmer",
    entities: list[str] | None = None,
    english_analyzer=None,
) -> EngineResult:
    """Pseudonymize ``text`` using ``vault``."""
    return _require_vault(vault).pseudonymize(
        text,
        profile=profile,
        entities=entities,
        english_analyzer=english_analyzer,
    )


def rehydrate(text: str, vault: Pseudonymizer) -> str:
    """Rehydrate ``text`` using known tokens from ``vault``."""
    return _require_vault(vault).rehydrate(text)
