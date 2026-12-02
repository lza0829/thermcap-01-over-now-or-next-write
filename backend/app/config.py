from __future__ import annotations
import os
from pathlib import Path

PROJECT_NAME = "烫限匣"
DB_PATH = Path(os.environ.get("THERMCAP_DB", str(Path(__file__).resolve().parents[2] / "data" / "thermcap.db")))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
