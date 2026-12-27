from khmer_pii import analyze, redact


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
