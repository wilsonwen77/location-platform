from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from modules.inventory.adapters.memory import MemoryInventoryRepository
from modules.inventory.application import start_count

sid = "10000000-0000-0000-0000-000000000010"
zone = "10000000-0000-0000-0000-000000000011"
session = start_count(sid, "P-1", [zone], "2026-11-01T08:00:00Z", "2026-11-01T08:01:00Z", [])
repo = MemoryInventoryRepository(); repo.save(session)
assert repo.get(sid) == session
print("RESULT: inventory port checks passed")
