from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from modules.inventory import api, domain

assert api.error_code(domain.InventoryItemsPending("x")) == "INVENTORY_ITEMS_PENDING"
assert api.error_code(domain.ValidationError("x")) == "VALIDATION_FAILED"
print("RESULT: inventory API contract checks passed")
