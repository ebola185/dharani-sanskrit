import json
from pathlib import Path

import pytest

FIX = Path(__file__).parent / "fixtures"
NUM = "一二三四五六七八九"


def cn(n: int) -> str:
    t, u = divmod(n, 10)
    return ("" if t == 0 else ("" if t == 1 else NUM[t - 1]) + "十") + ("" if u == 0 else NUM[u - 1])


def make_html(title: str, segs: list[str]) -> str:
    body = "".join(f'<span class="t">{s}</span><small class="inline-note">'
                   f'<span class="t">{cn(i + 1)}</span></small>' for i, s in enumerate(segs))
    return (f"<html><head><title>{title}</title></head><body><div id='body'>"
            f"<p>說咒曰：</p><p class=\"dharani\">{body}</p><p>說此呪已。</p></div></body></html>")


class FakeClient:
    """模擬 CBETA：搜尋時回傳含有該字串的版本。"""

    def __init__(self):
        self.versions = json.loads((FIX / "versions.json").read_text("utf-8"))
        self.calls = []

    def juan_html(self, work, juan):
        self.calls.append(("juan", work, juan))
        v = self.versions.get(work)
        if not v:
            raise LookupError(work)
        return make_html(v["title"], v["segs"])

    def search(self, q, rows=20, start=0):
        self.calls.append(("search", q))
        res = [{"work": w, "juan": 1, "title": v["title"], "byline": v["byline"]}
               for w, v in self.versions.items() if q in "".join(v["segs"]) or q in v["title"]]
        return {"num_found": len(res), "results": res}


@pytest.fixture
def fake():
    return FakeClient()
