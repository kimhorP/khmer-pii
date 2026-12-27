from __future__ import annotations

import re

from presidio_analyzer.predefined_recognizers import EmailRecognizer

# RFC 2606 reserves these TLDs for examples and testing, so tldextract has no
# public-suffix entry for them and Presidio's validator rejects valid addresses.
_RESERVED_TLD_EMAIL_RE = re.compile(
    r"@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.(?:example|invalid|localhost|test)\Z",
    re.IGNORECASE,
)


class KhmerEmailRecognizer(EmailRecognizer):
    """Presidio email recognizer that also accepts RFC 2606 reserved TLDs."""

    def validate_result(self, pattern_text: str) -> bool:
        if super().validate_result(pattern_text):
            return True
        return _RESERVED_TLD_EMAIL_RE.search(pattern_text) is not None
