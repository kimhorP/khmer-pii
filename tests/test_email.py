import pytest

from khmer_pii import analyze, redact
from khmer_pii.recognizers.email import MAX_EMAIL_LENGTH, KhmerEmailRecognizer


def _emails(text: str) -> list[tuple[str, str]]:
    results = analyze(text)
    return [(r.entity_type, text[r.start : r.end]) for r in results]


def test_email_standard_domain_is_detected():
    text = "អ៊ីមែលផ្ទាល់ខ្លួន៖ vireak.sok@example.com"
    results = analyze(text)
    assert [(r.entity_type, text[r.start : r.end]) for r in results] == [
        ("EMAIL_ADDRESS", "vireak.sok@example.com")
    ]


def test_email_reserved_example_tld_is_detected():
    text = "អ៊ីមែលក្រុមហ៊ុន៖ sok.vireak@mekongdigital.example"
    results = analyze(text)
    assert [(r.entity_type, text[r.start : r.end]) for r in results] == [
        ("EMAIL_ADDRESS", "sok.vireak@mekongdigital.example")
    ]
    assert redact(text).text == "អ៊ីមែលក្រុមហ៊ុន៖ <EMAIL_ADDRESS>"


@pytest.mark.parametrize(
    "address",
    [
        "sok@example.test",
        "sok.vireak@mekongdigital.invalid",
        "sok@demo.localhost",
        "user+tag@sub.example.com",
    ],
)
def test_email_reserved_and_standard_addresses_are_detected(address):
    assert _emails(f"Contact {address}") == [("EMAIL_ADDRESS", address)]


@pytest.mark.parametrize(
    "text",
    [
        "a@b@c.com",
        ".a@example.com",
        "a.@example.com",
        "a..b@example.com",
        "a@example",
        "a@example.",
        "a@-example.com",
        "a@example-.com",
        "a@example.c",
        "@example.com",
        "a@",
    ],
)
def test_email_rejects_malformed_addresses(text):
    assert _emails(text) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Contact: a.b@example.test, thanks", "a.b@example.test"),
        ("Contact: a.b@example.test.", "a.b@example.test"),
        ("(a.b@example.com)!", "a.b@example.com"),
        ("email<a.b@example.com>", "a.b@example.com"),
    ],
)
def test_email_match_excludes_adjacent_punctuation(text, expected):
    assert _emails(text) == [("EMAIL_ADDRESS", expected)]


def test_email_rejects_address_over_length_cap():
    recognizer = KhmerEmailRecognizer()
    too_long = "a" * MAX_EMAIL_LENGTH + "@example.com"
    assert not recognizer.validate_result(too_long)
    assert recognizer.validate_result("a@example.com")


def test_email_match_adjacent_to_khmer_letters_only_includes_ascii_email():
    text = "សុខa@example.com"
    assert _emails(text) == [("EMAIL_ADDRESS", "a@example.com")]


def test_email_match_does_not_absorb_trailing_khmer_letters():
    text = "a@example.comសុខ"
    assert _emails(text) == [("EMAIL_ADDRESS", "a@example.com")]
