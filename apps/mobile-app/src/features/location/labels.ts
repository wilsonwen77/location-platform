import type { FusedQuality } from "./fusion";
export function fusedQualityLabel(quality: FusedQuality): string { return { good: "定位良好", fair: "定位普通", stale: "資料過期", unknown: "尚無定位" }[quality]; }
