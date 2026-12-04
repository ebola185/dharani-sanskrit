"""CBETA 開放 API 用戶端（含磁碟快取）。

API 文件：https://cbdata.dila.edu.tw/stable/
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import httpx

API_BASE = os.environ.get("CBETA_API", "https://cbdata.dila.edu.tw/stable")
CACHE_DIR = Path(os.environ.get("CBETA_CACHE", Path(__file__).resolve().parent.parent / ".cache" / "cbeta"))
USER_AGENT = "dharani-sanskrit/0.1 (+https://github.com/)"


class CbetaClient:
    def __init__(self, base: str = API_BASE, cache_dir: Path | None = CACHE_DIR, timeout: float = 30.0,
                 transport: httpx.BaseTransport | None = None):
        self.base = base.rstrip("/")
        self.cache_dir = cache_dir
        self._http = httpx.Client(timeout=timeout, headers={"User-Agent": USER_AGENT}, transport=transport)

    def _get(self, path: str, params: dict[str, Any]) -> dict:
        key = hashlib.sha1(json.dumps([path, sorted(params.items())], ensure_ascii=False).encode()).hexdigest()
        cached = self.cache_dir / f"{key}.json" if self.cache_dir else None
        if cached and cached.exists():
            return json.loads(cached.read_text("utf-8"))
        resp = self._http.get(f"{self.base}/{path}", params=params)
        resp.raise_for_status()
        data = resp.json()
        if cached:
            cached.parent.mkdir(parents=True, exist_ok=True)
            cached.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
        return data

    def search(self, q: str, rows: int = 20, start: int = 0, category: str | None = None) -> dict:
        """全文搜尋。回傳 CBETA 原始結果（num_found, results[...]）。category 可用逗號分隔多個部類。"""
        params = {"q": q, "rows": rows, "start": start}
        if category:
            params["category"] = category
        return self._get("search", params)

    def title_search(self, q: str, rows: int = 30) -> dict:
        """經名搜尋（results[].content 為經名）。"""
        return self._get("search/title", {"q": q, "rows": rows})

    def category_facet(self, q: str) -> list:
        """各部類的命中數。"""
        return self._get("search/facet/category", {"q": q})

    def kwic(self, q: str, work: str, juan: int) -> dict:
        return self._get("search/kwic", {"q": q, "work": work, "juan": juan})

    def juan_html(self, work: str, juan: int) -> str:
        """取得某經某卷的 HTML。"""
        data = self._get("juans", {"work": work, "juan": juan})
        results = data.get("results") or []
        if not results:
            raise LookupError(f"CBETA 找不到 {work} 卷 {juan}")
        return results[0]
