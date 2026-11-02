"""Content packages stay data. Uploaded markup is not executed."""

from app.content.packages import plain_text, sanitise_package, validate_package


def test_import_rejects_a_broken_package_and_strips_markup():
    errors = validate_package({"format": "learnops-activity", "format_version": 1, "activity": {"type": "lesson"}})
    assert any("title" in error for error in errors)
    document = {
        "format": "learnops-activity",
        "format_version": 1,
        "activity": {
            "title": "Imported lesson",
            "type": "lesson",
            "learning_objectives": ["Read a chart"],
            "sections": [
                {
                    "title": "Start",
                    "blocks": [{"type": "html", "html": "<p>Hello</p><script>alert(1)</script>"}],
                }
            ],
            "questions": [],
        },
    }
    assert validate_package(document) == []
    cleaned = sanitise_package(document)
    assert cleaned["activity"]["sections"][0]["blocks"][0]["text"] == "Hello"
    assert "script" not in cleaned["activity"]["sections"][0]["blocks"][0]["text"]
    assert "alert" not in plain_text("<script>alert(1)</script>Visible")
