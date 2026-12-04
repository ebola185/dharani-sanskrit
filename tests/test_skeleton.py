"""Phase 0：骨架測試。"""

import yaml
from typer.testing import CliRunner

from mantra import __version__
from mantra.cli import app
from mantra.paths import CONFIG_DIR

runner = CliRunner()


def test_version_command():
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_unimplemented_commands_say_so():
    result = runner.invoke(app, ["reconstruct", "1"])
    assert result.exit_code == 1
    assert "尚未實作" in result.output


def test_config_files_load():
    for name in ["zhuyin_map.yaml", "mantra_aliases.yaml", "transcription_notes.yaml"]:
        data = yaml.safe_load((CONFIG_DIR / name).read_text(encoding="utf-8"))
        assert data, name


def test_zhuyin_map_covers_spec_table():
    m = yaml.safe_load((CONFIG_DIR / "zhuyin_map.yaml").read_text(encoding="utf-8"))
    assert m["vowels"]["ā"] == "ㄚˉ"
    assert m["consonants"]["g"] == "ㆣ"
    assert m["consonants"]["bh"] == "ㆠʰ"
