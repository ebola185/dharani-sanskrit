import pytest


@pytest.fixture(autouse=True)
def _isolated_settings(tmp_path, monkeypatch):
    """測試不讀使用者自己的 data/settings.json（例如改過的注音寫法）。"""
    import mantra.settings as st

    monkeypatch.setattr(st, "SETTINGS_PATH", tmp_path / "settings.json")
    monkeypatch.setattr(st, "CUSTOM_ZHUYIN_PATH", tmp_path / "zhuyin_custom.json")
