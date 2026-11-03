"""pytest collection-time 把 api-host/src 加進 sys.path，讓 test module 能 import api_host.*。

PLATFORM-T15-DEPLOY-SLICE2A：這個 conftest 只為 unit tests 服務；不影響
integration tests（它們走 Docker ＋ TestClient 另有 sys.path 設定）。
"""
from __future__ import annotations

import sys
from pathlib import Path


_API_HOST_SRC = Path(__file__).resolve().parents[3] / "apps" / "api-host" / "src"
if str(_API_HOST_SRC) not in sys.path:
    sys.path.insert(0, str(_API_HOST_SRC))
