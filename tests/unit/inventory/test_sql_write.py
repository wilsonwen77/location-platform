from modules.inventory.adapters.sql_write import InventoryWriteContext, SqlInventoryWriteRepository


class FakeConn:
    def __init__(self): self.calls = []
    def execute(self, statement, params): self.calls.append((str(statement), params))


def test_inventory_write_uses_db_context_and_upserts_items():
    conn = FakeConn()
    repo = SqlInventoryWriteRepository(conn, InventoryWriteContext("site", "actor"))
    session = type("S", (), {"id":"sid", "code":"C", "scope_zone_ids":(), "cutoff_at":"2026-01-01T00:00:00+00:00", "status":"draft", "created_at":None, "items":()})()
    repo.save(session)
    sql, params = conn.calls[0]
    assert "app.current_installation()" in sql and "app.current_tenant()" in sql
    assert params["site_id"] == "site" and params["created_by"] == "actor"

