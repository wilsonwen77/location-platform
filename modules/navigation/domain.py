from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import List, Optional, Tuple


class NavigationError(Exception):
    code = "NAVIGATION_INVALID_REQUEST"


class PositionUnknown(NavigationError):
    code = "NAVIGATION_POSITION_UNKNOWN"


class DestinationUnreachable(NavigationError):
    code = "NAVIGATION_DESTINATION_UNREACHABLE"


class ConnectorRequired(NavigationError):
    code = "NAVIGATION_CONNECTOR_REQUIRED"


@dataclass(frozen=True)
class RoutePoint:
    floor_id: str
    x: float
    y: float


@dataclass(frozen=True)
class FloorConnector:
    id: str
    from_floor_id: str
    from_x: float
    from_y: float
    to_floor_id: str
    to_x: float
    to_y: float
    label: str


@dataclass(frozen=True)
class RouteSegment:
    floor_id: str
    points: Tuple[Tuple[float, float], ...]


@dataclass(frozen=True)
class RouteRequest:
    site_id: str
    start: Optional[RoutePoint]
    destination: RoutePoint
    connectors: Tuple[FloorConnector, ...] = ()


@dataclass(frozen=True)
class RouteResult:
    status: str
    method: str
    accuracy_claim: str
    segments: Tuple[RouteSegment, ...]
    connector_ids: Tuple[str, ...]

    def to_contract(self):
        return {
            "status": self.status,
            "method": self.method,
            "accuracy_claim": self.accuracy_claim,
            "segments": [
                {"floor_id": segment.floor_id,
                 "points": [[x, y] for x, y in segment.points]}
                for segment in self.segments
            ],
            "connector_ids": list(self.connector_ids),
        }


def _validate_point(point: RoutePoint, field: str) -> None:
    if not point.floor_id or not all(isfinite(value) for value in (point.x, point.y)):
        raise NavigationError(f"{field} 座標無效")


def _same_floor_points(start: RoutePoint, destination: RoutePoint) -> Tuple[Tuple[float, float], ...]:
    if start.x == destination.x and start.y == destination.y:
        return ((start.x, start.y),)
    # 目前是確定性的預覽路線；正式障礙物／門禁圖層接入後再替換演算法。
    return ((start.x, start.y), (destination.x, start.y), (destination.x, destination.y))


def build_route(request: RouteRequest) -> RouteResult:
    if not request.site_id or request.destination is None:
        raise NavigationError("site_id 與 destination 必填")
    if request.start is None:
        raise PositionUnknown("目前位置未知，無法規劃路線")
    _validate_point(request.start, "start")
    _validate_point(request.destination, "destination")
    if request.start.floor_id == request.destination.floor_id:
        return RouteResult(
            status="preview", method="manhattan-preview", accuracy_claim="非 turn-by-turn；需實際幾何驗證",
            segments=(RouteSegment(request.start.floor_id, _same_floor_points(request.start, request.destination)),),
            connector_ids=(),
        )

    connector = next((item for item in request.connectors
                      if item.from_floor_id == request.start.floor_id
                      and item.to_floor_id == request.destination.floor_id), None)
    if connector is None:
        raise ConnectorRequired("跨樓層需要可用的樓梯或電梯連接點")
    return RouteResult(
        status="preview", method="connector-manhattan-preview", accuracy_claim="非 turn-by-turn；需實際幾何驗證",
        segments=(
            RouteSegment(request.start.floor_id, _same_floor_points(
                request.start, RoutePoint(request.start.floor_id, connector.from_x, connector.from_y))),
            RouteSegment(request.destination.floor_id, _same_floor_points(
                RoutePoint(request.destination.floor_id, connector.to_x, connector.to_y), request.destination)),
        ),
        connector_ids=(connector.id,),
    )
