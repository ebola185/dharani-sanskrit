"""測試用的假 CBETA 客戶端：用 tests/fixtures 的 XML 模擬 API。"""

from pathlib import Path

from mantra.cbeta.client import find_in_paragraph, normalize_work, strip_for_match
from mantra.cbeta.http import FetchError
from mantra.cbeta.models import SearchHit
from mantra.cbeta.parser import list_juans_in_xml, parse_xml_p5

FIX = Path(__file__).parent / "fixtures"


class FakeClient:
    def __init__(self, titles: dict[str, list[str]] | None = None, similar: bool = False):
        self.files = {}
        for f in FIX.glob("T*.xml"):
            vol, num = f.stem.split("n")
            self.files[f"T{num}"] = f
        self.titles = titles or {}
        self.similar = similar
        self.fetched: list[tuple[str, int]] = []

    def fetch(self, work, juan=1, **kw):
        work = normalize_work(work)
        if work not in self.files:
            raise FetchError(f"no {work}")
        self.fetched.append((work, juan))
        return parse_xml_p5(self.files[work].read_bytes(), juan)

    def search(self, keyword, rows=10, start=0, contexts=True, around=15):
        target = strip_for_match(keyword)
        hits = []
        for work, f in sorted(self.files.items()):
            data = f.read_bytes()
            for j in list_juans_in_xml(data):
                juan = parse_xml_p5(data, j)
                if any(find_in_paragraph(p, target) for p in juan.paragraphs):
                    hits.append(SearchHit(work, j, juan.title, juan.byline))
        return len(hits), hits[:rows]

    def search_title(self, title, rows=30):
        if not self.titles:
            raise FetchError("title search offline")
        return [{"work": w, "juans": 1, "title": title, "byline": "", "dynasty": ""}
                for w in self.titles.get(title, [])]

    def search_similar(self, text):
        raise FetchError("similar offline")
