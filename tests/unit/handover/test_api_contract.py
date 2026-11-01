from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from modules.handover import api, domain

assert api.error_code(domain.HandoverNotRecipient("x")) == "HANDOVER_NOT_RECIPIENT"
assert api.error_code(domain.AggregateVersionConflict("x")) == "AGGREGATE_VERSION_CONFLICT"
print("RESULT: handover API contract checks passed")
