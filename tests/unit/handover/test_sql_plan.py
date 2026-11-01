from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from modules.handover.adapters.sql_plan import HandoverSqlPlan

plan = HandoverSqlPlan()
assert plan.requires_transaction and plan.requires_rls_context
assert "row_version = :expected_version" in plan.update_handover
print("RESULT: handover SQL plan checks passed")
