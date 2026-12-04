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
        if work == "B0194":
            return "<html><head><title>中華大藏經總目錄</title></head><body><p>目錄</p></body></html>"
        if not v:
            raise LookupError(work)
        return make_html(v["title"], v["segs"])

    def search(self, q, rows=20, start=0, category=None):
        self.calls.append(("search", q, category))
        res = [{"work": w, "juan": 1, "title": v["title"], "byline": v["byline"], "category": "密教部類",
                "term_hits": 2} for w, v in self.versions.items() if q in "".join(v["segs"]) or q in v["title"]]
        if q == "大悲":  # 模擬一部沒有咒文的目錄書
            res.append({"work": "B0194", "juan": 4, "title": "中華大藏經總目錄", "byline": "", "category": "新編部類",
                        "term_hits": 9})
        if category:
            res = [r for r in res if r["category"] in category.split(",")]
        return {"num_found": len(res), "results": res[start:start + rows]}

    def title_search(self, q, rows=30):
        return {"results": [{"work": w, "content": v["title"], "byline": v["byline"], "juan": 1}
                            for w, v in self.versions.items() if q in v["title"]]}

    def category_facet(self, q):
        return [{"category_name": "密教部類", "docs": 4}, {"category_name": "新編部類", "docs": 1}]


@pytest.fixture
def fake():
    return FakeClient()
