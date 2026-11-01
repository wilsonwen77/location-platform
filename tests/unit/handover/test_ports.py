from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from modules.handover.adapters.memory import MemoryHandoverRepository
from modules.handover.application import create_shift_handover

a = "10000000-0000-0000-0000-000000000020"
b = "10000000-0000-0000-0000-000000000021"
hid = "10000000-0000-0000-0000-000000000022"
handover = create_shift_handover(hid, "P-2", a, b, "早班", "2026-11-01T08:00:00Z")
repo = MemoryHandoverRepository(); repo.save(handover)
assert repo.get(hid) == handover
print("RESULT: handover port checks passed")
