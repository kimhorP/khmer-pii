import http.client
import json
import socket
import threading
import urllib.error
import urllib.request

import pytest
from presidio_analyzer import RecognizerResult

from khmer_pii import demo
from khmer_pii.demo import create_server, handle_redact_request, load_demo_html

TEXT = "លោក សុខ ដារា ទូរសព្ទ 012 345 678"


def _body(payload) -> bytes:
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def _request(url: str, payload=None, headers=None, method=None):
    data = None
    request_headers = dict(headers or {})
    if payload is not None:
        data = payload if isinstance(payload, bytes) else _body(payload)
        request_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(
        url,
        data=data,
        headers=request_headers,
        method=method or ("POST" if data is not None else "GET"),
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            return response.status, response.headers, response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers, exc.read().decode("utf-8")


def _raw_request(port: int, method: str, path: str, host: str, headers=None, body=b""):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.putrequest(method, path, skip_host=True)
        connection.putheader("Host", host)
        for name, value in (headers or {}).items():
            connection.putheader(name, value)
        if body:
            connection.putheader("Content-Length", str(len(body)))
        connection.endheaders(body)
        response = connection.getresponse()
        return response.status, response.headers, response.read().decode("utf-8")
    finally:
        connection.close()


def test_handle_redact_request_valid_default():
    status, payload = handle_redact_request(_body({"text": TEXT}))
    assert status == 200
    assert payload["text"] == "លោក <PERSON> ទូរសព្ទ <PHONE_NUMBER>"
    items = {item["type"]: item for item in payload["items"]}
    assert items["PERSON"] == {
        "type": "PERSON",
        "value": "សុខ ដារា",
        "start": 4,
        "end": 12,
        "score": 0.7,
    }
    assert items["PHONE_NUMBER"] == {
        "type": "PHONE_NUMBER",
        "value": "012 345 678",
        "start": 21,
        "end": 32,
        "score": 0.85,
    }


@pytest.mark.parametrize(
    ("extra", "expected_text"),
    [
        ({"style": "placeholder", "placeholder": "[PII]"}, "លោក [PII] ទូរសព្ទ [PII]"),
        ({"style": "placeholder"}, "លោក <PERSON> ទូរសព្ទ <PHONE_NUMBER>"),
        ({"style": "redact"}, "លោក  ទូរសព្ទ "),
        ({"style": "mask"}, "លោក ******** ទូរសព្ទ ***********"),
    ],
)
def test_handle_redact_request_styles(extra, expected_text):
    status, payload = handle_redact_request(_body({"text": TEXT, **extra}))
    assert status == 200
    assert payload["text"] == expected_text
    assert len(payload["items"]) == 2


@pytest.mark.parametrize("raw", [b"{bad json", b"", b"\xff\xfe"])
def test_handle_redact_request_rejects_malformed_json(raw):
    status, payload = handle_redact_request(raw)
    assert status == 400
    assert "error" in payload


@pytest.mark.parametrize("payload", [[], "text"])
def test_handle_redact_request_rejects_non_object_json(payload):
    status, body = handle_redact_request(_body(payload))
    assert status == 400
    assert "error" in body


@pytest.mark.parametrize(
    "payload",
    [{}, {"profile": "khmer"}, {"text": ""}, {"text": "   "}, {"text": 123}],
)
def test_handle_redact_request_rejects_missing_text(payload):
    status, body = handle_redact_request(_body(payload))
    assert status == 400
    assert "text" in body["error"]


def test_handle_redact_request_rejects_unknown_profile():
    status, body = handle_redact_request(_body({"text": TEXT, "profile": "french"}))
    assert status == 400
    assert "Unknown profile" in body["error"]
    assert body["error"].count("khmer") == 1


def test_handle_redact_request_rejects_unknown_style():
    status, body = handle_redact_request(_body({"text": TEXT, "style": "reverse"}))
    assert status == 400
    assert "Unknown style" in body["error"]


def test_handle_redact_request_rejects_non_string_placeholder():
    status, body = handle_redact_request(_body({"text": TEXT, "placeholder": 5}))
    assert status == 400
    assert "placeholder" in body["error"]


@pytest.mark.parametrize(
    "raw",
    [
        b'{"text": "\\ud800"}',
        b'{"text": "hello", "placeholder": "\\ud800"}',
    ],
)
def test_handle_redact_request_rejects_lone_surrogates(raw):
    status, body = handle_redact_request(raw)
    assert status == 400
    assert "Unicode" in body["error"]


def test_handle_redact_request_caps_error_message_size():
    status, body = handle_redact_request(_body({"text": TEXT, "profile": "x" * 10000}))
    assert status == 400
    assert len(body["error"]) <= demo.MAX_ERROR_MESSAGE_CHARS + 3


def test_origin_validation_rejects_userinfo_and_control_chars():
    port = 8765
    assert demo._origin_allowed(f"http://127.0.0.1:{port}", port)
    assert not demo._origin_allowed(f"http://user@127.0.0.1:{port}", port)
    assert not demo._origin_allowed(f" http://127.0.0.1:{port}", port)
    assert not demo._origin_allowed(f"\x00http://127.0.0.1:{port}", port)
    assert not demo._origin_allowed(f"http://127.0.0.1:{port}\t", port)
    assert not demo._origin_allowed(f"http://127.0.0.1:{port}#", port)


def test_handle_redact_request_caps_placeholder_length():
    status, body = handle_redact_request(
        _body({"text": TEXT, "placeholder": "x" * (demo.MAX_PLACEHOLDER_CHARS + 1)})
    )
    assert status == 413
    assert "placeholder" in body["error"]


def test_handle_redact_request_caps_text_length(monkeypatch):
    monkeypatch.setattr(demo, "MAX_TEXT_CHARS", 5)
    status, body = handle_redact_request(_body({"text": "0123456789"}))
    assert status == 413
    assert "too long" in body["error"]


def test_handle_redact_request_rejects_text_one_over_default_cap():
    status, body = handle_redact_request(_body({"text": "a" * (demo.MAX_TEXT_CHARS + 1)}))
    assert status == 413
    assert "too long" in body["error"]


def test_handle_redact_request_accepts_placeholder_at_default_cap():
    status, payload = handle_redact_request(
        _body(
            {
                "text": TEXT,
                "placeholder": "x" * demo.MAX_PLACEHOLDER_CHARS,
            }
        )
    )
    assert status == 200
    assert "x" * demo.MAX_PLACEHOLDER_CHARS in payload["text"]


def test_handle_redact_request_caps_response_size(monkeypatch):
    monkeypatch.setattr(demo, "MAX_RESPONSE_BYTES", 10)
    status, body = handle_redact_request(_body({"text": TEXT}))
    assert status == 413
    assert "too large" in body["error"]


def test_handle_redact_request_maps_spacy_length_error_to_413(monkeypatch):
    def fail(*args, **kwargs):
        raise ValueError("[E088] Text of length 99 exceeds maximum of 10.")

    monkeypatch.setattr(demo, "analyze", fail)
    status, body = handle_redact_request(_body({"text": TEXT}))
    assert status == 413
    assert "too long" in body["error"]
    assert "E088" not in body["error"]


def test_handle_redact_request_uses_shared_style_mapper_once(monkeypatch):
    calls = []
    real_analyze = demo.analyze
    real_build = demo.build_operators
    real_redact_analyzed = demo.redact_analyzed

    def spy_analyze(text, profile="khmer", entities=None, english_analyzer=None):
        calls.append(("analyze", profile))
        return real_analyze(
            text,
            profile=profile,
            entities=entities,
            english_analyzer=english_analyzer,
        )

    def spy_build(style, placeholder=None):
        operators = real_build(style, placeholder=placeholder)
        calls.append(("build", style, placeholder, operators))
        return operators

    def spy_redact_analyzed(text, results, operators=None):
        calls.append(("redact", operators))
        return real_redact_analyzed(text, results, operators)

    monkeypatch.setattr(demo, "analyze", spy_analyze)
    monkeypatch.setattr(demo, "build_operators", spy_build)
    monkeypatch.setattr(demo, "redact_analyzed", spy_redact_analyzed)

    status, _ = handle_redact_request(_body({"text": TEXT, "style": "mask"}))
    assert status == 200
    assert calls[0][0] == "build"
    assert calls[0][1] == "mask"
    assert calls[0][2] is None
    operators = calls[0][3]
    assert calls[1] == ("analyze", "khmer")
    assert calls[2] == ("redact", operators)


def test_handle_redact_request_items_match_merged_redaction(monkeypatch):
    text = "abcdef 0123456789"

    def fake_analyze(text, profile="khmer", entities=None, english_analyzer=None):
        return [
            RecognizerResult("ADDRESS", 0, len(text), 0.5),
            RecognizerResult("PHONE_NUMBER", 7, len(text), 0.9),
        ]

    monkeypatch.setattr(demo, "analyze", fake_analyze)
    status, payload = handle_redact_request(_body({"text": text}))
    assert status == 200
    assert len(payload["items"]) == 1
    item = payload["items"][0]
    assert (item["start"], item["end"]) == (0, len(text))
    assert item["value"] == text
    assert payload["text"] == f"<{item['type']}>"


def test_load_demo_html_is_self_contained_and_safe():
    html = load_demo_html()
    assert "<!doctype html>" in html.lower()
    assert 'id="input-text"' in html
    assert 'id="profile"' in html
    assert 'id="style"' in html
    assert 'id="placeholder"' in html
    assert 'id="profile-warning"' in html
    assert "Latin-script person names need the optional spaCy model" in html
    assert 'id="redact-button"' in html
    assert 'id="output-text"' in html
    assert 'id="copy-button"' in html
    assert 'id="detection-list"' in html
    for value in ("khmer", "english", "bilingual"):
        assert f'value="{value}"' in html
    for value in ("placeholder", "redact", "mask"):
        assert f'value="{value}"' in html
    assert "innerHTML" not in html
    assert "textContent" in html
    assert ".value =" in html
    assert "https://" not in html
    assert "http://" not in html
    assert "<link" not in html.lower()
    assert "src=" not in html.lower()
    assert "\u2014" not in html
    assert "\u2013" not in html


def test_server_serves_page_and_api_on_ephemeral_port(capsys):
    server = create_server(0)
    host, port = server.server_address[:2]
    assert host == "127.0.0.1"
    thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": 0.01},
        daemon=True,
    )
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"

        status, headers, body = _request(base + "/")
        assert status == 200
        assert headers.get("Content-Type") == "text/html; charset=utf-8"
        assert "default-src 'none'" in headers.get("Content-Security-Policy", "")
        assert "frame-ancestors 'none'" in headers.get("Content-Security-Policy", "")
        assert headers.get("X-Frame-Options") == "DENY"
        assert headers.get("X-Content-Type-Options") == "nosniff"
        assert headers.get("Referrer-Policy") == "no-referrer"
        assert body == load_demo_html()

        status, headers, body = _request(base + "/api/redact", {"text": TEXT})
        assert status == 200
        assert headers.get("Content-Type") == "application/json; charset=utf-8"
        payload = json.loads(body)
        assert payload["text"] == "លោក <PERSON> ទូរសព្ទ <PHONE_NUMBER>"
        assert {item["type"] for item in payload["items"]} == {"PERSON", "PHONE_NUMBER"}

        status, headers, body = _request(base + "/api/redact", {"text": "x", "profile": "french"})
        assert status == 400
        assert "error" in json.loads(body)

        status, headers, body = _request(
            base + "/api/redact",
            {"text": TEXT},
            headers={"Content-Type": "text/plain"},
        )
        assert status == 415
        assert headers.get("Content-Type") == "application/json; charset=utf-8"
        assert "error" in json.loads(body)

        for method in ("PUT", "DELETE", "OPTIONS", "PATCH"):
            status, headers, body = _request(base + "/api/redact", method=method)
            assert status == 405
            assert headers.get("Content-Type") == "application/json; charset=utf-8"
            assert headers.get("Allow") == "GET, POST"
            assert "error" in json.loads(body)

        for method in ("HEAD", "TRACE", "FOO"):
            status, headers, body = _raw_request(
                port, method, "/api/redact", host=f"127.0.0.1:{port}"
            )
            assert status == 405
            assert headers.get("Allow") == "GET, POST"
            assert headers.get("X-Frame-Options") == "DENY"
            assert headers.get("X-Content-Type-Options") == "nosniff"
            content_length = int(headers.get("Content-Length", "0"))
            assert content_length > 0
            if method == "HEAD":
                assert body == ""
            else:
                assert len(body.encode("utf-8")) == content_length
                assert "error" in json.loads(body)

        status, headers, body = _request(
            base + "/api/redact",
            {"text": TEXT},
            headers={"Origin": "http://evil.example"},
        )
        assert status == 403
        assert "error" in json.loads(body)

        status, headers, body = _request(
            base + "/api/redact",
            {"text": TEXT},
            headers={"Origin": f"http://localhost:{port}"},
        )
        assert status == 200

        status, headers, body = _request(
            base + "/api/redact",
            {"text": TEXT},
            headers={"Origin": f"http://user@127.0.0.1:{port}"},
        )
        assert status == 403
        assert "error" in json.loads(body)

        status, headers, body = _raw_request(
            port,
            "POST",
            "/api/redact",
            host="evil.example",
            headers={"Content-Type": "application/json"},
            body=_body({"text": TEXT}),
        )
        assert status == 403
        assert "error" in json.loads(body)

        status, headers, body = _request(base + "/missing")
        assert status == 404
        assert "error" in json.loads(body)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert "012 345 678" not in output
    assert "សុខ ដារា" not in output


def test_server_rejects_busy_requests_when_concurrency_slot_full(capsys):
    server = create_server(0, max_workers=1)
    host, port = server.server_address[:2]
    assert host == "127.0.0.1"
    server._request_slots.acquire()
    thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": 0.01},
        daemon=True,
    )
    thread.start()
    try:
        status, headers, body = _request(f"http://127.0.0.1:{port}/")
        assert status == 503
        assert headers.get("Content-Type") == "application/json; charset=utf-8"
        assert headers.get("X-Frame-Options") == "DENY"
        assert headers.get("X-Content-Type-Options") == "nosniff"
        assert headers.get("Cache-Control") == "no-store"
        assert "frame-ancestors 'none'" in headers.get("Content-Security-Policy", "")
        assert "busy" in json.loads(body)["error"].lower()
    finally:
        server._request_slots.release()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert "Traceback" not in capsys.readouterr().err


def test_server_malformed_request_returns_json_with_security_headers(capsys):
    server = create_server(0)
    _host, port = server.server_address[:2]
    thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": 0.01},
        daemon=True,
    )
    thread.start()
    try:
        sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        try:
            sock.sendall(b"THIS IS NOT HTTP\r\n\r\n")
            chunks = []
            while True:
                data = sock.recv(4096)
                if not data:
                    break
                chunks.append(data)
        finally:
            sock.close()
        response = b"".join(chunks).decode("ascii", "replace")
        head, _, body = response.partition("\r\n\r\n")
        status_line = head.splitlines()[0]
        assert " 400 " in status_line
        assert "Content-Type: application/json" in head
        assert "X-Frame-Options: DENY" in head
        assert "X-Content-Type-Options: nosniff" in head
        assert "error" in json.loads(body)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert "Traceback" not in capsys.readouterr().err


def test_server_handles_client_disconnect_without_traceback(capsys):
    server = create_server(0)
    _host, port = server.server_address[:2]
    thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": 0.01},
        daemon=True,
    )
    thread.start()
    try:
        sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        sock.sendall(b"POST /api/redact HTTP/1.0\r\nContent-Length: 100\r\n\r\n{")
        sock.close()
        status, _, body = _request(f"http://127.0.0.1:{port}/")
        assert status == 200
        assert "input-text" in body
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    output = capsys.readouterr()
    assert "Traceback" not in output.out + output.err


def test_serve_prints_url_and_opens_browser(monkeypatch, capsys):
    closed = []

    class FakeServer:
        server_address = ("127.0.0.1", 8123)

        def serve_forever(self):
            raise KeyboardInterrupt

        def server_close(self):
            closed.append(True)

    opened = []
    monkeypatch.setattr(demo, "create_server", lambda port: FakeServer())
    monkeypatch.setattr(demo.webbrowser, "open", lambda url: opened.append(url))

    assert demo.serve(port=8123) == 0
    out = capsys.readouterr().out
    assert "http://127.0.0.1:8123/" in out
    assert "Ctrl+C" in out
    assert opened == ["http://127.0.0.1:8123/"]
    assert closed == [True]


def test_serve_no_browser_skips_open(monkeypatch):
    class FakeServer:
        server_address = ("127.0.0.1", 8124)

        def serve_forever(self):
            raise KeyboardInterrupt

        def server_close(self):
            pass

    opened = []
    monkeypatch.setattr(demo, "create_server", lambda port: FakeServer())
    monkeypatch.setattr(demo.webbrowser, "open", lambda url: opened.append(url))

    assert demo.serve(port=8124, open_browser=False) == 0
    assert opened == []


def test_serve_reports_bind_error(monkeypatch, capsys):
    def fail(port):
        raise OSError("address already in use")

    monkeypatch.setattr(demo, "create_server", fail)
    assert demo.serve(port=8125) == 1
    assert "cannot start demo server" in capsys.readouterr().err
