from slowcontrol import config


def test_empty_and_example_values_are_missing(monkeypatch):
    settings = {"EMPTY": "", "EXAMPLE": "change-me", "UNSET": None, "GOOD": "value"}
    monkeypatch.setattr(config, "REQUIRED", settings)
    assert config.missing_settings() == ["EMPTY", "EXAMPLE", "UNSET"]
