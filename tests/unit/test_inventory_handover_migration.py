from pathlib import Path

sql = (Path(__file__).resolve().parents[2] / "infra" / "migrations" / "0027_inventory_handover.sql").read_text(encoding="utf-8")
for table in ("inventory_sessions", "inventory_items", "handovers", "handover_items"):
    assert f"CREATE TABLE {table}" in sql
    assert f"ALTER TABLE %I ENABLE ROW LEVEL SECURITY" in sql
assert "row_version =" not in sql  # schema only; mutation belongs to API transaction
assert "GRANT SELECT, INSERT, UPDATE" in sql
print("RESULT: inventory/handover migration static checks passed")
