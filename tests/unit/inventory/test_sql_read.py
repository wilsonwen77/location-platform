from pathlib import Path
import sys
from datetime import datetime, timezone
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from modules.inventory.adapters.sql_read import SqlInventoryReadRepository

CUTOFF_AT = datetime(2026, 11, 1, 8, tzinfo=timezone.utc)
STARTED_AT = datetime(2026, 11, 1, 9, tzinfo=timezone.utc)
COMPLETED_AT = datetime(2026, 11, 1, 10, tzinfo=timezone.utc)

# adapter SELECT 欄位 (11 項)：
# [0] id [1] code [2] scope_zone_ids [3] cutoff_at [4] status [5] created_at
# [6] started_by [7] started_at [8] completed_by [9] completed_at [10] row_version
FULL_ROW = (
    "10000000-0000-0000-0000-000000000001",
    "C",
    [],
    CUTOFF_AT,
    "draft",
    None,
    "op-alice",
    STARTED_AT,
    "op-bob",
    COMPLETED_AT,
    3,
)

MINIMAL_ROW = (
    "10000000-0000-0000-0000-000000000002",
    "D",
    [],
    CUTOFF_AT,
    "draft",
    None,
    None,
    None,
    None,
    None,
    None,
)


class Result:
    def __init__(self, row=None, rows=()): self.row, self.rows = row, list(rows)
    def first(self): return self.row
    def fetchall(self): return self.rows


class Conn:
    """預設回滿欄 FULL_ROW 的 fake。T-DEBT-05 修復：欄位數 11、不再 IndexError。"""
    def __init__(self, row=FULL_ROW):
        self.calls = 0
        self._row = row

    def execute(self, *_args, **_kwargs):
        self.calls += 1
        return Result(self._row) if self.calls == 1 else Result(rows=[])


def test_sql_read_returns_draft_status() -> None:
    """T-DEBT-05 修復後：fake tuple 給滿 11 欄、adapter row[7]-row[10] 不再 IndexError。"""
    session = SqlInventoryReadRepository(Conn()).get("10000000-0000-0000-0000-000000000001")
    assert session is not None
    assert session.status == "draft"


def test_sql_read_maps_full_timestamp_columns() -> None:
    """T-DEBT-05 regression：確保 adapter 正確映射 row[6]-row[10]（started_by/at、completed_by/at、row_version）。

    修前：fake tuple 7 項 → IndexError on row[7]
    修後：fake tuple 11 項 → 完整映射
    """
    session = SqlInventoryReadRepository(Conn()).get("10000000-0000-0000-0000-000000000001")
    assert session is not None
    assert session.started_by == "op-alice"
    assert session.started_at == STARTED_AT.isoformat()
    assert session.completed_by == "op-bob"
    assert session.completed_at == COMPLETED_AT.isoformat()
    assert session.row_version == 3


def test_sql_read_handles_nullable_timestamp_columns() -> None:
    """T-DEBT-05 regression：row[6]-row[10] 允許 NULL；adapter 不應崩。"""
    session = SqlInventoryReadRepository(Conn(row=MINIMAL_ROW)).get("10000000-0000-0000-0000-000000000002")
    assert session is not None
    assert session.started_by is None
    assert session.started_at is None
    assert session.completed_by is None
    assert session.completed_at is None
    assert session.row_version == 1  # adapter line 38：int(row[10] or 1)


def test_sql_read_rejects_short_row_like_t_debt_05_root_cause() -> None:
    """T-DEBT-05 故意違規活證：只給 7 項的 fake tuple、確認當年 IndexError 被重現。

    這證明 regression 真能擋下舊 bug：若未來 fake 回縮到 7 欄、此 test 應 PASS（即 IndexError 真的發生）。
    """
    import pytest
    SHORT_ROW = ("x", "C", [], CUTOFF_AT, "draft", None, 1)  # 只 7 項、模擬 T-DEBT-05 原始 fake
    with pytest.raises(IndexError):
        SqlInventoryReadRepository(Conn(row=SHORT_ROW)).get("x")


if __name__ == "__main__":
    test_sql_read_returns_draft_status()
    test_sql_read_maps_full_timestamp_columns()
    test_sql_read_handles_nullable_timestamp_columns()
    test_sql_read_rejects_short_row_like_t_debt_05_root_cause()
    print("RESULT: inventory SQL read checks passed (4 cases)")
