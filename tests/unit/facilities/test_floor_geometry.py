#!/usr/bin/env python3
"""Floor geometry application checks: scope, optional floor filter and contract projection."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from modules.facilities import application, domain  # noqa: E402

SITE = "50000000-0000-0000-0000-0000000000a1"
FLOOR = "52000000-0000-0000-0000-0000000000a1"


zone = domain.FloorZone(
    id="53000000-0000-0000-0000-0000000000a1", code="LAB", name="實驗室",
    zone_type="normal", polygon=[[0.0, 0.0], [10.0, 0.0], [10.0, 8.0]],
)
item = domain.FloorGeometry(
    id=FLOOR, site_id=SITE, code="2F", name="二樓", level_number=2.0,
    scale_m_per_unit=1.0, width_m=10.0, height_m=8.0, zones=[zone],
)


class Repo:
    def __init__(self, allowed=True):
        self.allowed = allowed

    def site_in_scope(self, site_id):
        return self.allowed and site_id == SITE

    def list_floor_geometry(self, site_id, floor_id=None):
        return [item] if floor_id in (None, FLOOR) else []


assert application.list_floor_geometry(Repo(), site_id=SITE) == {"items": [item.to_contract()]}
assert application.list_floor_geometry(Repo(), site_id=SITE, floor_id=FLOOR)["items"][0]["floor_id"] == FLOOR

for value in ("bad", None):
    try:
        application.list_floor_geometry(Repo(), site_id=value)  # type: ignore[arg-type]
    except domain.ValidationError:
        pass
    else:
        raise AssertionError("invalid site UUID must be rejected")

try:
    application.list_floor_geometry(Repo(False), site_id=SITE)
except domain.ScopeDenied:
    pass
else:
    raise AssertionError("out-of-scope site must be rejected")

print("RESULT: floor geometry application checks passed")
