#!/usr/bin/env python3
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from modules.navigation.domain import (ConnectorRequired, FloorConnector, PositionUnknown,
                                        RoutePoint, RouteRequest, build_route)


def point(floor, x, y):
    return RoutePoint(floor_id=floor, x=x, y=y)


same = build_route(RouteRequest("site-a", point("2F", 1, 2), point("2F", 8, 9)))
assert same.status == "preview"
assert same.method == "manhattan-preview"
assert len(same.segments) == 1
assert same.segments[0].points[-1] == (8, 9)

connector = FloorConnector("lift-1", "2F", 4, 4, "3F", 2, 2, "電梯")
cross = build_route(RouteRequest("site-a", point("2F", 1, 2), point("3F", 8, 9), (connector,)))
assert cross.connector_ids == ("lift-1",)
assert [segment.floor_id for segment in cross.segments] == ["2F", "3F"]

try:
    build_route(RouteRequest("site-a", point("2F", 1, 2), point("3F", 8, 9)))
except ConnectorRequired:
    pass
else:
    raise AssertionError("cross-floor route without connector must be rejected")

try:
    build_route(RouteRequest("site-a", None, point("2F", 8, 9)))
except PositionUnknown:
    pass
else:
    raise AssertionError("unknown start must be rejected")

print("RESULT: navigation domain checks passed")
