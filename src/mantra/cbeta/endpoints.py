"""CBETA API 端點（2026-12-04 實測，詳見 docs/cbeta_api.md）。"""

API_BASE = "https://cbdata.dila.edu.tw/stable"

# 全文檢索：回傳命中的經（work）與卷（juan）清單。檢索時會忽略夾注，
# 所以「麼抳鉢訥銘」能命中原文「麼抳鉢訥銘(二合)」。
SEARCH = f"{API_BASE}/search"  # ?q=...&rows=...&start=...
# 關鍵字上下文：必須帶 work，可加 juan、around。回傳行號與含夾注的上下文。
KWIC = f"{API_BASE}/search/kwic"  # ?q=...&work=T0251&juan=1&around=20
# 經名檢索：回傳經名含關鍵字的經（2026-12-04 實測）。
SEARCH_TITLE = f"{API_BASE}/search/title"  # ?q=大悲心陀羅尼&rows=30
# 相似段落檢索（模糊比對），回傳 work、juan、linehead（如 T08n0252_p0849b12）。
SEARCH_SIMILAR = f"{API_BASE}/search/similar"  # ?q=揭帝揭帝般羅揭帝…
# 經目資訊：經名、譯者、朝代、冊別、卷數。
WORKS = f"{API_BASE}/works"  # ?work=T0251
# 整卷內容（HTML 片段，行號在 span.lb，正文在 span.t）。
JUANS = f"{API_BASE}/juans"  # ?work=T0251&juan=1&work_info=1

# 備援：CBETA 在 GitHub 公開的 TEI P5 XML。
XML_P5_RAW = "https://raw.githubusercontent.com/cbeta-org/xml-p5/master"  # /T/T08/T08n0251.xml

USER_AGENT = "mantra-tool/0.0.1 (dharani research CLI)"
MIN_INTERVAL_SECONDS = 1.0  # 禮貌抓取：每秒最多一次請求
