import type { IndoorFloorGeometry, LivePosition } from "./model";

interface Props {
  geometry: IndoorFloorGeometry;
  positions: readonly LivePosition[];
  onSelect?: (position: LivePosition) => void;
}

function point(point: readonly [number, number], heightM: number): string {
  return `${point[0]},${heightM - point[1]}`;
}

/** 只呈現已通過 parseIndoorFloorGeometry 的室內資料；沒有幾何資料時由外層顯示空狀態。 */
export function FloorPlan2D({ geometry, positions, onSelect }: Props) {
  return (
    <div className="cop-floor-plan" aria-label={`${geometry.floorId} 室內平面圖`}>
      <svg viewBox={`0 0 ${geometry.widthM} ${geometry.heightM}`} role="img" preserveAspectRatio="xMidYMid meet">
        <rect x="0" y="0" width={geometry.widthM} height={geometry.heightM} fill="#0b1620" stroke="#4f7180" strokeWidth="0.25" />
        {geometry.zones.map((zone) => (
          <polygon key={zone.id} points={zone.polygon.map((p) => point(p, geometry.heightM)).join(" ")} fill="#12394a" stroke="#2dd4bf" strokeWidth="0.2" />
        ))}
        {geometry.walls.map((wall, index) => (
          <line key={index} x1={wall.start[0]} y1={geometry.heightM - wall.start[1]} x2={wall.end[0]} y2={geometry.heightM - wall.end[1]} stroke="#d9f0f4" strokeWidth="0.35" />
        ))}
        {positions.map((position) => (
          <circle
            key={position.id}
            cx={position.localX as number}
            cy={geometry.heightM - (position.localY as number)}
            r="0.55"
            fill="#facc15"
            stroke="#fff7ed"
            strokeWidth="0.18"
            role="button"
            tabIndex={0}
            aria-label={position.assetId || "室內物件"}
            onClick={() => onSelect?.(position)}
            onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") onSelect?.(position); }}
          />
        ))}
      </svg>
      <small>{geometry.floorId}｜牆線 {geometry.walls.length} 條｜區域 {geometry.zones.length} 個｜定位點 {positions.length} 個</small>
    </div>
  );
}
