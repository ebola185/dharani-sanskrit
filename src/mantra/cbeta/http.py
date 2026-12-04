"""有快取、限速、重試的 HTTP 客戶端。

- 所有成功的回應（HTTP 200）都存進 SQLite 快取，下次直接讀快取，不再連線。
- 對同一主機每秒最多送出 1 次請求（禮貌抓取）。
- 連線錯誤或 5xx／429 會重試，間隔逐次加長。
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import httpx

from mantra.cbeta.endpoints import MIN_INTERVAL_SECONDS, USER_AGENT
from mantra.paths import CACHE_DIR


class FetchError(RuntimeError):
    """外部資源無法取得。"""


def cache_key(url: str, params: dict | None) -> str:
    if not params:
        return url
    return f"{url}?{urlencode(sorted((k, str(v)) for k, v in params.items()))}"


class CachedHttp:
    def __init__(
        self,
        cache_path: Path | None = None,
        *,
        min_interval: float = MIN_INTERVAL_SECONDS,
        retries: int = 3,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
        offline: bool = False,
        refresh: bool = False,
        sleep=time.sleep,
    ) -> None:
        self.cache_path = cache_path or CACHE_DIR / "http_cache.sqlite"
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.cache_path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS responses ("
            " key TEXT PRIMARY KEY, url TEXT, status INTEGER, content_type TEXT,"
            " body BLOB, fetched_at REAL)"
        )
        self.min_interval = min_interval
        self.retries = retries
        self.offline = offline  # True：只讀快取，不連線
        self.refresh = refresh  # True：忽略快取重新抓取
        self._sleep = sleep
        self._last_request: dict[str, float] = {}
        self.client = httpx.Client(
            headers={"User-Agent": USER_AGENT},
            timeout=timeout,
            follow_redirects=True,
            transport=transport,
        )
        self.network_requests = 0  # 實際連線次數（測試用）

    def close(self) -> None:
        self.client.close()
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # -- 快取 -------------------------------------------------------------
    def cached(self, url: str, params: dict | None = None) -> bytes | None:
        row = self.db.execute(
            "SELECT body FROM responses WHERE key = ?", (cache_key(url, params),)
        ).fetchone()
        return row[0] if row else None

    def _store(self, key: str, url: str, resp: httpx.Response) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO responses VALUES (?, ?, ?, ?, ?, ?)",
            (key, url, resp.status_code, resp.headers.get("content-type", ""), resp.content, time.time()),
        )
        self.db.commit()

    # -- 限速 -------------------------------------------------------------
    def _throttle(self, url: str) -> None:
        host = urlsplit(url).netloc
        last = self._last_request.get(host)
        if last is not None:
            wait = self.min_interval - (time.monotonic() - last)
            if wait > 0:
                self._sleep(wait)
        self._last_request[host] = time.monotonic()

    # -- 主要介面 ---------------------------------------------------------
    def get_bytes(self, url: str, params: dict | None = None) -> bytes:
        key = cache_key(url, params)
        if not self.refresh:
            body = self.cached(url, params)
            if body is not None:
                return body
        if self.offline:
            raise FetchError(f"離線模式且快取中沒有：{key}")

        last_err: Exception | None = None
        for attempt in range(self.retries):
            self._throttle(url)
            self.network_requests += 1
            try:
                resp = self.client.get(url, params=params)
            except httpx.TransportError as e:
                last_err = e
            else:
                if resp.status_code == 200:
                    self._store(key, url, resp)
                    return resp.content
                if resp.status_code == 429 or resp.status_code >= 500:
                    last_err = FetchError(f"HTTP {resp.status_code}：{key}")
                    retry_after = resp.headers.get("retry-after", "")
                    if retry_after.isdigit():
                        self._sleep(min(int(retry_after), 60))
                else:
                    raise FetchError(f"HTTP {resp.status_code}：{key}")
            if attempt < self.retries - 1:
                self._sleep(2 ** attempt)
        raise FetchError(f"無法連線（重試 {self.retries} 次）：{key}｜{type(last_err).__name__}: {last_err}")

    def get_text(self, url: str, params: dict | None = None) -> str:
        return self.get_bytes(url, params).decode("utf-8")

    def get_json(self, url: str, params: dict | None = None):
        return json.loads(self.get_bytes(url, params))
