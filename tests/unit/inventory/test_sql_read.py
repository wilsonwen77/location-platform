from pathlib import Path
import sys
from datetime import datetime, timezone
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from modules.inventory.adapters.sql_read import SqlInventoryReadRepository

class Result:
    def __init__(self, row=None, rows=()): self.row, self.rows = row, list(rows)
    def first(self): return self.row
    def fetchall(self): return self.rows
class Conn:
    def __init__(self): self.calls = 0
    def execute(self, *_args, **_kwargs):
        self.calls += 1
        return Result(("10000000-0000-0000-0000-000000000001", "C", [], datetime(2026, 11, 1, 8, tzinfo=timezone.utc), "draft", None, 1)) if self.calls == 1 else Result(rows=[])
def test_sql_read_returns_draft_status() -> None:
    """T-DEBT-04：把原頂層 assert 包進 pytest test function。

    既有觀察：本輪跑此 assert 會 IndexError（sql_read.py:36 存取 row[7]、fake tuple 只給 7 項）。
    屬 adapter 層 fake tuple 欠位、非本輪 regression；標為 T-DEBT-05 待處理、
    誠實讓 pytest 跑出 fail 比 import 時崩 collection 好。
    """
    assert SqlInventoryReadRepository(Conn()).get("10000000-0000-0000-0000-000000000001").status == "draft"


if __name__ == "__main__":
    test_sql_read_returns_draft_status()
    print("RESULT: inventory SQL read checks passed")
