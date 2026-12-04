"""專案路徑設定。可用環境變數 MANTRA_HOME 指定資料根目錄。"""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(os.environ.get("MANTRA_HOME", Path(__file__).resolve().parents[2]))
CONFIG_DIR = PROJECT_ROOT / "config"
DATA_DIR = PROJECT_ROOT / "data"
CACHE_DIR = DATA_DIR / "cache"
LEXICON_DIR = DATA_DIR / "lexicon"
PHONOLOGY_DIR = DATA_DIR / "phonology"
REFERENCE_DIR = DATA_DIR / "reference"
DB_PATH = DATA_DIR / "mantra.db"
