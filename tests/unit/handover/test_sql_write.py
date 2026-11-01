from modules.handover.adapters.sql_write import HandoverWriteContext, SqlHandoverWriteRepository


class FakeConn:
    def __init__(self): self.calls = []
    def execute(self, statement, params): self.calls.append((str(statement), params))


def test_handover_write_keeps_site_context_outside_request_body():
    conn = FakeConn()
    repo = SqlHandoverWriteRepository(conn, HandoverWriteContext("site"))
    handover = type("H", (), {"id":"hid", "code":"C", "from_user_id":"from", "to_user_id":"to", "shift_label":"night", "inventory_session_id":None, "status":"draft", "rejection_reason":None, "created_at":None, "submitted_at":None, "accepted_at":None, "rejected_at":None, "row_version":1, "items":()})()
    repo.save(handover)
    sql, params = conn.calls[0]
    assert "app.current_installation()" in sql and params["site_id"] == "site"

