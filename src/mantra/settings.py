"""使用者偏好設定（data/settings.json）。目前只有注音寫法。"""

from __future__ import annotations

import json

from mantra.paths import CONFIG_DIR, DATA_DIR

SETTINGS_PATH = DATA_DIR / "settings.json"
# 使用者在「字母對照表」改過的注音（依寫法分開存；更新程式時不會被覆蓋）
CUSTOM_ZHUYIN_PATH = DATA_DIR / "zhuyin_custom.json"
TABLES = ("vowels", "consonants", "modifiers")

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


def load_custom() -> dict:
    try:
        data = json.loads(CUSTOM_ZHUYIN_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def zhuyin_map(style: str | None = None) -> dict:
    """某種寫法的注音對照表（內建表＋使用者修改）。"""
    import copy

    from mantra.script.zhuyin import load_map

    style = style or load()["zhuyin_style"]
    m = copy.deepcopy(load_map(zhuyin_map_path(style)))
    for table, items in load_custom().get(style, {}).items():
        if table in TABLES:
            m[table].update({k: v for k, v in items.items() if k in m[table] and v})
    return m


def set_custom_zhuyin(style: str, changes: dict[str, str]) -> list[str]:
    """修改注音（key 為 IAST 字母）；值與內建表相同或空白就恢復預設。回傳有改動的字母。"""
    from mantra.script.zhuyin import load_map

    zhuyin_map_path(style)  # 檢查寫法名稱
    base = load_map(zhuyin_map_path(style))
    data = load_custom()
    mine = data.setdefault(style, {})
    changed = []
    for key, val in changes.items():
        val = (val or "").strip()
        table = next((t for t in TABLES if key in base[t]), None)
        if table is None:
            continue
        before = mine.get(table, {}).get(key, base[table][key])
        if not val or val == base[table][key]:
            mine.get(table, {}).pop(key, None)
        else:
            mine.setdefault(table, {})[key] = val
        if (val or base[table][key]) != before:
            changed.append(key)
    data[style] = {t: v for t, v in mine.items() if v}
    CUSTOM_ZHUYIN_PATH.parent.mkdir(parents=True, exist_ok=True)
    CUSTOM_ZHUYIN_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return changed


def reset_custom_zhuyin(style: str) -> None:
    data = load_custom()
    data.pop(style, None)
    CUSTOM_ZHUYIN_PATH.parent.mkdir(parents=True, exist_ok=True)
    CUSTOM_ZHUYIN_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
