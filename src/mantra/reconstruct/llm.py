"""LLM 補充（可選）：規則法分數過低時，請 Claude 提出 IAST 候選。

- 需要安裝 `pip install "mantra-tool[llm]"`（anthropic 套件），並設定 ANTHROPIC_API_KEY
  （或用 `ant auth login` 登入）。沒有設定就自動略過，不影響其他功能。
- 回傳的每個候選都標記 source = "llm"，報告中顯示為「LLM 推測」，不可當成定論。
- 送出的資料只有：漢字原文、夾注、其他譯本的對應句、規則法的候選。
"""

from __future__ import annotations

import json
import os

from .candidates import Candidate

MODEL = "claude-opus-5-5"

SCHEMA = {
    "type": "object",
    "properties": {
        "candidates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "iast": {"type": "string", "description": "IAST with diacritics, words separated by spaces"},
                    "confidence": {"type": "number", "description": "0 to 1"},
                    "rationale": {"type": "string", "description": "Traditional Chinese explanation"},
                },
                "required": ["iast", "confidence", "rationale"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["candidates"],
    "additionalProperties": False,
}

SYSTEM = (
    "你是梵語與漢譯佛典音譯的研究助手。使用者給你一句咒語的漢字音譯（含夾注，如 引、二合）、"
    "其他譯本的對應句、以及規則法產生的候選。請提出 1 到 3 個最可能的梵語原文（IAST，含變音符號），"
    "每個附 0 到 1 的信心與繁體中文理由（說明依據哪些字的音、哪些夾注、哪個梵語詞）。"
    "不確定時給較低的信心，不要捏造出處；若是非梵語的咒語音節，照音轉寫並說明。"
)


def available() -> bool:
    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
            or os.environ.get("ANTHROPIC_PROFILE") or os.environ.get("MANTRA_LLM") == "1"):
        return False
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


def suggest(segment_text: str, parallels: list[str], rule_candidates: list[Candidate],
            client=None) -> list[Candidate]:
    """回傳 LLM 候選；失敗時回傳空串列並不拋出例外（LLM 只是補充）。"""
    import anthropic

    client = client or anthropic.Anthropic()
    lines = [f"本句（含夾注）：{segment_text}"]
    if parallels:
        lines.append("其他譯本的對應句：" + "；".join(parallels))
    if rule_candidates:
        lines.append("規則法候選（分數）：" + "；".join(f"{c.text}（{c.score:.2f}）" for c in rule_candidates[:5]))
    try:
        resp = client.beta.messages.create(
            model=MODEL,
            max_tokens=4000,
            system=SYSTEM,
            messages=[{"role": "user", "content": "\n".join(lines)}],
            output_config={"effort": "high", "format": {"type": "json_schema", "schema": SCHEMA}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.APIConnectionError:
        return []
    except anthropic.APIStatusError:
        return []
    if resp.stop_reason in ("refusal", "max_tokens"):
        return []
    text = next((b.text for b in resp.content if b.type == "text"), "")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return []
    out = []
    for c in data.get("candidates", [])[:3]:
        conf = max(0.0, min(float(c.get("confidence", 0)), 1.0))
        # LLM 的自評信心打折後才放進排序，避免蓋過有出處的對照
        out.append(Candidate(c["iast"].strip(), round(0.8 * conf, 3), "llm",
                             f"LLM 推測（{resp.model}）：{c.get('rationale', '')}"))
    return out
