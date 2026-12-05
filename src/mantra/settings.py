"""使用者偏好設定（data/settings.json）。目前只有注音寫法。"""

from __future__ import annotations

import json

from mantra.paths import CONFIG_DIR, DATA_DIR

SETTINGS_PATH = DATA_DIR / "settings.json"

# 注音寫法：代號 → (名稱, 對照表檔名, 範例說明)
ZHUYIN_STYLES = {
    "standard": ("擴充字母寫法", "zhuyin_map.yaml", "濁音用 ㆣ ㆠ ㆢ 或 ˬ、長音 ˉ、捲舌 ˳；例：ㆣㄚ ㄉㄝ"),
    "dakuten": ("濁音點寫法（Excel 友善）", "zhuyin_map_dakuten.yaml", "濁音 ﾞ、長音 ~、捲舌加「.」；例：ㄍﾞㄚ-ㄉㄝ"),
}
DEFAULTS = {"zhuyin_style": "standard"}


def load() -> dict:
    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return {**DEFAULTS, **{k: v for k, v in data.items() if k in DEFAULTS}}


def save(**changes) -> dict:
    data = load()
    data.update({k: v for k, v in changes.items() if k in DEFAULTS})
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def zhuyin_map_path(style: str | None = None) -> str:
    style = style or load()["zhuyin_style"]
    if style not in ZHUYIN_STYLES:
        raise ValueError(f"不認得的注音寫法：{style}（可用：{', '.join(ZHUYIN_STYLES)}）")
    return str(CONFIG_DIR / ZHUYIN_STYLES[style][1])
