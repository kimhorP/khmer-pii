"""Local browser demo for khmer-pii, built only on the standard library."""

from __future__ import annotations

import json
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from urllib.parse import urlsplit

from .profiles import PROFILES, analyze
from .redact import STYLES, build_operators, redact_analyzed

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
MAX_REQUEST_BYTES = 1_000_000
MAX_TEXT_CHARS = 1_000_000
MAX_PLACEHOLDER_CHARS = 256
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
MAX_ERROR_MESSAGE_CHARS = 512
MAX_ERROR_RESPONSE_BYTES = 4096
MAX_CONCURRENT_REQUESTS = 8
REQUEST_TIMEOUT_SECONDS = 10
_ALLOWED_HOSTS = {"127.0.0.1", "localhost"}
_DEMO_CSP = (
    "default-src 'none'; "
    "script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; "
    "connect-src 'self'; "
    "img-src 'none'; "
    "font-src 'none'; "
    "base-uri 'none'; "
    "form-action 'none'; "
    "frame-ancestors 'none'"
)


def load_demo_html() -> str:
    """Load the packaged demo page."""
    return resources.files("khmer_pii").joinpath("demo.html").read_text(encoding="utf-8")


def _error(status: int, message: str) -> tuple[int, dict]:
    if len(message) > MAX_ERROR_MESSAGE_CHARS:
        message = message[:MAX_ERROR_MESSAGE_CHARS] + "..."
    return status, {"error": message}


def _has_lone_surrogate(value: str) -> bool:
    return any(0xD800 <= ord(char) <= 0xDFFF for char in value)


def handle_redact_request(raw_body: bytes) -> tuple[int, dict]:
    """Validate and process a demo redaction request.

    Returns ``(status_code, response_body)``. Item ``value`` is the original text
    for the span that was redacted. Pasted text is never logged or stored.
    """
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _error(400, "Request body must be valid JSON.")
    if not isinstance(payload, dict):
        return _error(400, "Request body must be a JSON object.")

    text = payload.get("text")
    if not isinstance(text, str) or not text.strip():
        return _error(400, "Field 'text' is required and must be a non-empty string.")
    if _has_lone_surrogate(text):
        return _error(400, "Field 'text' contains invalid Unicode.")
    if len(text) > MAX_TEXT_CHARS:
        return _error(413, "Field 'text' is too long.")

    profile = payload.get("profile", "khmer")
    if not isinstance(profile, str) or profile not in PROFILES:
        valid = ", ".join(repr(name) for name in PROFILES)
        return _error(400, f"Unknown profile {profile!r}. Valid profiles are: {valid}.")

    style = payload.get("style", "placeholder")
    if not isinstance(style, str) or style not in STYLES:
        valid = ", ".join(repr(name) for name in STYLES)
        return _error(400, f"Unknown style {style!r}. Valid styles are: {valid}.")

    placeholder = payload.get("placeholder")
    if placeholder is not None and not isinstance(placeholder, str):
        return _error(400, "Field 'placeholder' must be a string.")
    if placeholder is not None and _has_lone_surrogate(placeholder):
        return _error(400, "Field 'placeholder' contains invalid Unicode.")
    if placeholder is not None and len(placeholder) > MAX_PLACEHOLDER_CHARS:
        return _error(
            413,
            f"Field 'placeholder' must be at most {MAX_PLACEHOLDER_CHARS} characters.",
        )

    try:
        operators = build_operators(style, placeholder=placeholder)
        results = analyze(text, profile=profile)
        redacted, applied = redact_analyzed(text, results, operators)
    except ValueError as exc:
        if "exceeds maximum" in str(exc):
            return _error(413, "Field 'text' is too long.")
        return _error(400, str(exc))

    items = [
        {
            "type": result.entity_type,
            "value": text[result.start : result.end],
            "start": result.start,
            "end": result.end,
            "score": round(float(result.score), 4),
        }
        for result in applied
    ]
    response = {"text": redacted.text, "items": items}
    encoded = json.dumps(response, ensure_ascii=False).encode("utf-8")
    if len(encoded) > MAX_RESPONSE_BYTES:
        return _error(413, "Redaction response is too large.")
    return 200, response


def _split_host_port(value: str) -> tuple[str, int | None] | None:
    host = value.strip()
    if not host or host.startswith("["):
        return None
    if ":" in host:
        name, _, port_text = host.rpartition(":")
        if not port_text.isdigit():
            return None
        return name.lower(), int(port_text)
    return host.lower(), None


def _host_allowed(value: str, server_port: int) -> bool:
    parsed = _split_host_port(value)
    if parsed is None:
        return False
    name, port = parsed
    if name not in _ALLOWED_HOSTS:
        return False
    return port is None or port == server_port


def _origin_allowed(value: str, server_port: int) -> bool:
    if not value or value != value.strip():
        return False
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        return False
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        return False
    if parsed.scheme != "http" or not parsed.netloc:
        return False
    if "@" in parsed.netloc or parsed.username is not None or parsed.password is not None:
        return False
    if "#" in value or "?" in value:
        return False
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        return False
    if port is not None and port != server_port:
        return False
    if port is None and server_port != 80:
        return False
    return (parsed.hostname or "").lower() in _ALLOWED_HOSTS


def _security_header_lines(include_csp: bool = False) -> list[str]:
    headers = [
        "Cache-Control: no-store",
        "X-Content-Type-Options: nosniff",
        "X-Frame-Options: DENY",
        "Referrer-Policy: no-referrer",
    ]
    if include_csp:
        headers.append(f"Content-Security-Policy: {_DEMO_CSP}")
    return headers


class DemoRequestHandler(BaseHTTPRequestHandler):
    """Serve the demo page and JSON redaction endpoint without request logging."""

    server_version = "khmer-pii-demo"
    sys_version = ""
    timeout = REQUEST_TIMEOUT_SECONDS

    def log_message(self, fmt: str, *args) -> None:
        return None

    def _send(
        self,
        status: int,
        body: bytes,
        content_type: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for header in _security_header_lines(include_csp=content_type.startswith("text/html")):
            name, value = header.split(": ", 1)
            self.send_header(name, value)
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if getattr(self, "command", None) != "HEAD":
            self.wfile.write(body)

    def _send_json(
        self,
        status: int,
        payload: dict,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if status >= 400 and len(body) > MAX_ERROR_RESPONSE_BYTES:
            body = json.dumps({"error": "Request error."}).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8", extra_headers)

    def _request_allowed(self) -> bool:
        server_port = int(self.server.server_port)
        host = self.headers.get("Host", "")
        if not _host_allowed(host, server_port):
            return False
        origin = self.headers.get("Origin")
        return not (origin is not None and not _origin_allowed(origin, server_port))

    def _reject_disallowed_request(self) -> None:
        self._send_json(403, {"error": "Host or Origin is not allowed."})

    def _method_not_allowed(self) -> None:
        if not self._request_allowed():
            self._reject_disallowed_request()
            return
        self._send_json(
            405,
            {"error": "Method not allowed."},
            {"Allow": "GET, POST"},
        )

    def do_PUT(self) -> None:
        self._method_not_allowed()

    def do_DELETE(self) -> None:
        self._method_not_allowed()

    def do_OPTIONS(self) -> None:
        self._method_not_allowed()

    def do_PATCH(self) -> None:
        self._method_not_allowed()

    def do_HEAD(self) -> None:
        self._method_not_allowed()

    def do_TRACE(self) -> None:
        self._method_not_allowed()

    def do_CONNECT(self) -> None:
        self._method_not_allowed()

    def send_error(self, code, message=None, explain=None) -> None:
        if getattr(self, "request_version", None) in (None, "HTTP/0.9"):
            self.request_version = self.protocol_version
        if code == 501:
            self._method_not_allowed()
            return
        self._send_json(code, {"error": message or f"HTTP error {code}."})

    def do_GET(self) -> None:
        if not self._request_allowed():
            self._reject_disallowed_request()
            return
        path = urlsplit(self.path).path
        if path != "/":
            self._send_json(404, {"error": "Not found."})
            return
        try:
            html = load_demo_html()
        except (FileNotFoundError, ModuleNotFoundError):
            self._send_json(500, {"error": "Demo page is missing from the package."})
            return
        self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")

    def do_POST(self) -> None:
        if not self._request_allowed():
            self._reject_disallowed_request()
            return
        path = urlsplit(self.path).path
        if path != "/api/redact":
            self._send_json(404, {"error": "Not found."})
            return

        content_type = self.headers.get("Content-Type", "")
        media_type = content_type.split(";", 1)[0].strip().lower()
        if media_type != "application/json":
            self._send_json(415, {"error": "Content-Type must be application/json."})
            return

        raw_length = self.headers.get("Content-Length")
        try:
            length = int(raw_length) if raw_length is not None else 0
        except ValueError:
            self._send_json(400, {"error": "Invalid Content-Length header."})
            return
        if length <= 0:
            self._send_json(400, {"error": "Request body must be valid JSON."})
            return
        if length > MAX_REQUEST_BYTES:
            self._send_json(413, {"error": "Request body is too large."})
            return

        raw_body = self.rfile.read(length)
        try:
            status, payload = handle_redact_request(raw_body)
        except Exception:  # noqa: BLE001 - never leak pasted text or tracebacks
            self._send_json(500, {"error": "Internal server error."})
            return
        self._send_json(status, payload)


class DemoHTTPServer(ThreadingHTTPServer):
    """Threaded demo server with a request concurrency cap and quiet errors."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        request_handler,
        *,
        max_workers: int = MAX_CONCURRENT_REQUESTS,
    ) -> None:
        super().__init__(server_address, request_handler)
        self._request_slots = threading.BoundedSemaphore(max_workers)

    def process_request(self, request, client_address) -> None:
        if not self._request_slots.acquire(blocking=False):
            try:
                body = json.dumps({"error": "Demo server is busy."}).encode("utf-8")
                header_lines = [
                    "HTTP/1.0 503 Service Unavailable",
                    "Content-Type: application/json; charset=utf-8",
                    f"Content-Length: {len(body)}",
                    *_security_header_lines(include_csp=True),
                    "Connection: close",
                    "",
                    "",
                ]
                response = "\r\n".join(header_lines).encode("ascii") + body
                request.sendall(response)
            except OSError:
                pass
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._request_slots.release()
            raise

    def process_request_thread(self, request, client_address) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._request_slots.release()

    def handle_error(self, request, client_address) -> None:
        return None


def create_server(
    port: int = DEFAULT_PORT,
    *,
    max_workers: int = MAX_CONCURRENT_REQUESTS,
) -> DemoHTTPServer:
    """Create the demo HTTP server bound to 127.0.0.1 only."""
    return DemoHTTPServer(
        (DEFAULT_HOST, port),
        DemoRequestHandler,
        max_workers=max_workers,
    )


def serve(port: int = DEFAULT_PORT, open_browser: bool = True) -> int:
    """Run the demo server until interrupted."""
    try:
        server = create_server(port)
    except (OSError, OverflowError, ValueError) as exc:
        print(
            f"error: cannot start demo server on {DEFAULT_HOST}:{port}: {exc}",
            file=sys.stderr,
        )
        return 1

    host, bound_port = server.server_address[:2]
    url = f"http://{host}:{bound_port}/"
    print(f"khmer-pii demo: {url}", flush=True)
    print("Press Ctrl+C to stop.", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
