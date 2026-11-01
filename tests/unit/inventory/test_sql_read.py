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
assert SqlInventoryReadRepository(Conn()).get("10000000-0000-0000-0000-000000000001").status == "draft"
print("RESULT: inventory SQL read checks passed")
