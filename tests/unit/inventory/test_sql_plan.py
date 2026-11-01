from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from modules.inventory.adapters.sql_plan import InventorySqlPlan

plan = InventorySqlPlan()
assert plan.requires_transaction and plan.requires_rls_context
assert "row_version = :expected_version" in plan.update_session
print("RESULT: inventory SQL plan checks passed")
