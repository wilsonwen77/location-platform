from __future__ import annotations

from math import isfinite
from typing import Any, Dict, Optional, Tuple

from .domain import FloorConnector, RoutePoint, RouteRequest, build_route


def _point(raw: Any, field: str) -> Optional[RoutePoint]:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError(f"{field} 必須是 object")
    floor_id = raw.get("floor_id")
    x, y = raw.get("x"), raw.get("y")
    if (not isinstance(floor_id, str) or not floor_id.strip()
            or isinstance(x, bool) or not isinstance(x, (int, float)) or not isfinite(x)
            or isinstance(y, bool) or not isinstance(y, (int, float)) or not isfinite(y)):
        raise ValueError(f"{field} 必須包含有效的 floor_id、x、y")
    return RoutePoint(floor_id=floor_id, x=float(x), y=float(y))


def plan_route(*, site_id: str, body: Any) -> Dict[str, Any]:
    if not isinstance(body, dict):
        raise ValueError("body 必須是 JSON object")
    destination = _point(body.get("destination"), "destination")
    if destination is None:
        raise ValueError("destination 必填")
    raw_connectors = body.get("connectors", [])
    if not isinstance(raw_connectors, list):
        raise ValueError("connectors 必須是陣列")
    connectors_list = []
    for item in raw_connectors:
        if not isinstance(item, dict):
            raise ValueError("connectors 每一筆必須是 object")
        values = (item.get("id"), item.get("from_floor_id"), item.get("from_x"), item.get("from_y"),
                  item.get("to_floor_id"), item.get("to_x"), item.get("to_y"), item.get("label", ""))
        if (not isinstance(values[0], str) or not values[0].strip()
                or not isinstance(values[1], str) or not values[1].strip()
                or not isinstance(values[4], str) or not values[4].strip()
                or isinstance(values[2], bool) or not isinstance(values[2], (int, float)) or not isfinite(values[2])
                or isinstance(values[3], bool) or not isinstance(values[3], (int, float)) or not isfinite(values[3])
                or isinstance(values[5], bool) or not isinstance(values[5], (int, float)) or not isfinite(values[5])
                or isinstance(values[6], bool) or not isinstance(values[6], (int, float)) or not isfinite(values[6])
                or not isinstance(values[7], str)):
            raise ValueError("connectors 欄位無效")
        connectors_list.append(FloorConnector(
            id=values[0], from_floor_id=values[1], from_x=float(values[2]), from_y=float(values[3]),
            to_floor_id=values[4], to_x=float(values[5]), to_y=float(values[6]), label=values[7],
        ))
    connectors: Tuple[FloorConnector, ...] = tuple(connectors_list)
    return build_route(RouteRequest(
        site_id=site_id, start=_point(body.get("start"), "start"),
        destination=destination, connectors=connectors,
    )).to_contract()
