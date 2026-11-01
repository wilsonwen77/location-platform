from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from modules.handover.adapters.sql_read import SqlHandoverReadRepository

class Result:
    def __init__(self, row=None, rows=()): self.row, self.rows = row, list(rows)
    def first(self): return self.row
    def fetchall(self): return self.rows
class Conn:
    def __init__(self): self.calls = 0
    def execute(self, *_args, **_kwargs):
        self.calls += 1
        return Result(("10000000-0000-0000-0000-000000000001", "H", "10000000-0000-0000-0000-000000000002", "10000000-0000-0000-0000-000000000003", "早班", "draft", None, None, None, None, None, 1)) if self.calls == 1 else Result(rows=[])
assert SqlHandoverReadRepository(Conn()).get("10000000-0000-0000-0000-000000000001").status == "draft"
print("RESULT: handover SQL read checks passed")
