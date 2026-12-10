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

# 古典梵語連音規則摘要。寫進系統提示，要求 Claude 的 IAST 符合規則，並在佛教混合梵語／咒語慣用形與規則不同時說明。
SANDHI_RULES = """\
【古典梵語連音規則（Pāṇini）——IAST 必須符合，例外須說明】
一、母音連音
- 同類母音合長：a/ā+a/ā→ā；i/ī+i/ī→ī；u/ū+u/ū→ū；ṛ+ṛ→ṝ。
- Guṇa／Vṛddhi：a/ā+i/ī→e；a/ā+u/ū→o；a/ā+ṛ→ar；a/ā+e/ai→ai；a/ā+o/au→au。
- 半母音化：i/ī、u/ū、ṛ 遇異類母音→y、v、r。
- 詞末 e/o 遇短 a：a 脫落，寫作 e '／o '（只有這種情況用 avagraha，以 ASCII 撇號 ' 表示）；
  詞末 e 遇其他母音→a 並留空格；詞末 ai→ā、au→āv。
二、止聲（visarga，-s／-ḥ）
- -as+濁子音→-o（namas+ratna→namo ratna）；-as+短 a→-o '（namas+amitābhāya→namo 'mitābhāya）。
- -as+a 以外的母音→-a 並留空格（namas+ārya→nama ārya），不可寫成 namo 'rya。
- -ās+濁子音或母音→-ā 並留空格。
- 其他母音後的 -s（-is、-us…）+濁子音或母音→-r；後面是 r 時 r 脫落、前母音延長。
- 遇 c/ch→ś；遇 ṭ/ṭh→ṣ；遇 t/th→s；遇 k/kh/p/ph/ś/ṣ/s 或句末→ḥ。
三、子音連音與詞內規則
- 詞末清塞音（k、ṭ、t、p）遇母音或濁子音→g、ḍ、d、b；遇鼻音可變為同部位鼻音（-t+n/m→-n）。
- 詞末 -m 遇子音→ṃ（或同部位鼻音），遇母音或句末保留 -m。
- Ruki：詞內 s 在 i/ī/u/ū/ṛ/ṝ/e/ai/o/au/r/k 之後→ṣ（abhiṣeka）。
- Nati：詞內 n 在 r/ṛ/ṝ/ṣ 之後、中間沒有齒音／顎音／捲舌音阻隔→ṇ（karuṇā、nārāyaṇa）。
四、佛教咒語的慣例
- 咒語常保留佛教混合梵語（BHS）或傳統咒語拼法（例如母音前仍作 namo、呼格 -e 連用），
  可以採用，但要在理由中說明它與古典規則的差異，並依漢字音譯判斷譯者讀的是哪一種。
"""

SYSTEM = (
    "你是梵語與漢譯佛典音譯的研究助手。使用者給你一句咒語的漢字音譯（含夾注，如 引、二合）、"
    "其他譯本的對應句、以及規則法產生的候選。請提出 1 到 3 個最可能的梵語原文（IAST，含變音符號），"
    "每個附 0 到 1 的信心與繁體中文理由（說明依據哪些字的音、哪些夾注、哪個梵語詞、套用了哪些連音規則）。"
    "不確定時給較低的信心，不要捏造出處；若是非梵語的咒語音節，照音轉寫並說明。\n\n" + SANDHI_RULES
)

EXPLAIN_SCHEMA = {
    "type": "object",
    "properties": {
        "pada_patha": {"type": "string", "description": "詞分本：連音前的各詞原形與格位，以 + 連接"},
        "sandhi_breakdown": {"type": "string", "description": "逐步說明套用的連音規則（繁體中文）"},
        "morphology": {"type": "string", "description": "每個詞的詞幹／詞根、詞性、格數性或動詞形式（繁體中文）"},
        "meaning": {"type": "string", "description": "整句與各詞的語義（繁體中文）"},
        "phonetic_notes": {"type": "string", "description": "梵漢對音考證：每個漢字對應的梵音、夾注的作用、各譯本差異（繁體中文）"},
        "suggested_iast": {"type": "string", "description": "若認為目前的 IAST 應修改，給出建議寫法；同意則重複原寫法"},
        "confidence": {"type": "number", "description": "對 suggested_iast 的信心，0 到 1"},
    },
    "required": ["pada_patha", "sandhi_breakdown", "morphology", "meaning", "phonetic_notes",
                 "suggested_iast", "confidence"],
    "additionalProperties": False,
}

EXPLAIN_SYSTEM = (
    "你是專精古典梵語音韻（Pāṇini 連音規則）、佛教混合梵語、悉曇學與中古漢語對音的佛典校勘助手。"
    "使用者給你一句咒語的漢字音譯（含夾注）、其他譯本的對應句，以及目前採用的 IAST 與它的來源。"
    "請解說這一句：先給詞分本，再說明連音、詞法、語義與梵漢對音。IAST 一律用標準變音符號，"
    "說明用繁體中文（台灣學術用語）。這是研究輔助：不確定就明說，不要捏造梵本出處或文獻。\n\n" + SANDHI_RULES
)


class LLMError(RuntimeError):
    pass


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


def explain(segment_text: str, parallels: list[str], iast: str, source: str, client=None) -> tuple[dict, str]:
    """請 Claude 解說一句咒語。回傳 (解說, 模型名稱)；失敗時拋出 LLMError（介面會顯示原因）。"""
    try:
        import anthropic
    except ImportError as e:
        raise LLMError("沒有安裝 anthropic 套件") from e

    client = client or anthropic.Anthropic()
    lines = [f"本句（含夾注）：{segment_text}"]
    if parallels:
        lines.append("其他譯本的對應句：" + "；".join(parallels))
    lines.append(f"目前採用的 IAST：{iast or '（無）'}（來源：{source or '無'}）")
    try:
        resp = client.beta.messages.create(
            model=MODEL,
            max_tokens=8000,
            system=EXPLAIN_SYSTEM,
            messages=[{"role": "user", "content": "\n".join(lines)}],
            output_config={"effort": "high", "format": {"type": "json_schema", "schema": EXPLAIN_SCHEMA}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.AuthenticationError as e:
        raise LLMError("API 金鑰無效，請到「設定」重新設定") from e
    except anthropic.APIConnectionError as e:
        raise LLMError("連不到 Claude API，請確認網路") from e
    except anthropic.APIStatusError as e:
        raise LLMError(f"Claude API 回傳錯誤（HTTP {e.status_code}）") from e
    if resp.stop_reason == "refusal":
        raise LLMError("Claude 沒有回答這一句")
    if resp.stop_reason == "max_tokens":
        raise LLMError("回答太長被截斷，請再試一次")
    text = next((b.text for b in resp.content if b.type == "text"), "")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise LLMError("Claude 的回覆格式不正確，請再試一次") from e
    data["suggested_iast"] = " ".join(str(data.get("suggested_iast", "")).split())
    data["confidence"] = max(0.0, min(float(data.get("confidence", 0) or 0), 1.0))
    return data, resp.model


# ---------------------------------------------------------------------------
# 工作表用：請 Claude 直接還原一列的 IAST（綜合所有版本、夾注、上下文）
# ---------------------------------------------------------------------------

RESTORE_SCHEMA = {
    "type": "object",
    "properties": {
        "candidates": {
            "type": "array",
            "description": "1 到 3 個候選，最可能的放第一個",
            "items": {
                "type": "object",
                "properties": {
                    "iast": {"type": "string", "description": "IAST（標準變音符號），詞與詞之間用空格；複合詞可用連字號"},
                    "confidence": {"type": "number", "description": "0 到 1"},
                    "words": {"type": "string", "description": "逐詞：詞（詞幹、格數性或詞性）意義；用；分隔（繁體中文）"},
                    "rationale": {"type": "string", "description": "依據：哪個版本的哪些字對應哪些梵音、夾注的作用、版本差異、連音（繁體中文，150 字內）"},
                },
                "required": ["iast", "confidence", "words", "rationale"],
                "additionalProperties": False,
            },
        },
        "caution": {"type": "string", "description": "需要使用者特別留意的不確定處；沒有就留空字串"},
    },
    "required": ["candidates", "caution"],
    "additionalProperties": False,
}

RESTORE_SYSTEM = (
    "你是專精漢譯佛典咒語梵漢對音、佛教混合梵語、悉曇學與古典梵語（Pāṇini 連音規則）的校勘助手。"
    "使用者給你工作表中的一列：同一句咒語在各譯本的漢字音譯（含夾注，如 引、二合、半音、去、上、反切；"
    "括號中的國字數字是句數，不發音），可能還有使用者目前的 IAST、簡譯、註解，以及前後幾列的 IAST 作為上下文。"
    "請綜合所有版本還原這一句的梵語原文：\n"
    "- 以對音最完整、最早或有夾注的版本為主，用其他版本互相印證；版本間有增減字時說明採用哪一種。\n"
    "- 儘量對應到真實的梵語詞（佛名、菩薩名、咒語常用詞），並符合連音規則；咒語音節（oṃ、hūṃ、phaṭ、svāhā 等）照慣例寫。\n"
    "- 上下文中同樣的詞要寫法一致。若使用者目前的 IAST 已正確，就把它列為第一候選並說明理由。\n"
    "- 這是學術推測：不確定時降低信心並在 caution 說明，不要捏造梵本、出處或文獻。\n"
    "IAST 一律用標準變音符號（ā ī ū ṛ ṃ ḥ ṅ ñ ṭ ḍ ṇ ś ṣ），不要用 â 之類的替代寫法。說明用繁體中文（台灣學術用語）。\n\n"
    + SANDHI_RULES
)


def restore_row(versions: list[str], *, current_iast: str = "", translation: str = "", note: str = "",
                context: list[str] | None = None, client=None) -> tuple[dict, str]:
    """請 Claude 還原工作表的一列。回傳 ({candidates, caution}, 模型名稱)；失敗拋出 LLMError。"""
    try:
        import anthropic
    except ImportError as e:
        raise LLMError("沒有安裝 anthropic 套件") from e
    if not versions:
        raise LLMError("這一列沒有任何版本的漢字")
    client = client or anthropic.Anthropic()
    lines = ["【這一列各版本的漢字音譯】"] + [f"- {v}" for v in versions]
    if current_iast:
        lines.append(f"【使用者目前的 IAST】{current_iast}")
    if translation:
        lines.append(f"【簡譯】{translation}")
    if note:
        lines.append(f"【註解】{note[:600]}")
    if context:
        lines.append("【上下文（前後列）】\n" + "\n".join(context))
    try:
        resp = client.beta.messages.create(
            model=MODEL,
            max_tokens=8000,
            system=RESTORE_SYSTEM,
            messages=[{"role": "user", "content": "\n".join(lines)}],
            output_config={"effort": "high", "format": {"type": "json_schema", "schema": RESTORE_SCHEMA}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.AuthenticationError as e:
        raise LLMError("API 金鑰無效，請到「設定」重新設定") from e
    except anthropic.APIConnectionError as e:
        raise LLMError("連不到 Claude API，請確認網路") from e
    except anthropic.APIStatusError as e:
        raise LLMError(f"Claude API 回傳錯誤（HTTP {e.status_code}）") from e
    if resp.stop_reason == "refusal":
        raise LLMError("Claude 沒有回答這一句")
    if resp.stop_reason == "max_tokens":
        raise LLMError("回答太長被截斷，請再試一次")
    text = next((b.text for b in resp.content if b.type == "text"), "")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise LLMError("Claude 的回覆格式不正確，請再試一次") from e
    cands = []
    for c in data.get("candidates", [])[:3]:
        iast = " ".join(str(c.get("iast", "")).split())
        if iast:
            cands.append({"iast": iast, "confidence": max(0.0, min(float(c.get("confidence", 0) or 0), 1.0)),
                          "words": str(c.get("words", "")), "rationale": str(c.get("rationale", ""))})
    if not cands:
        raise LLMError("Claude 沒有給出候選，請再試一次")
    return {"candidates": cands, "caution": str(data.get("caution", ""))}, resp.model
