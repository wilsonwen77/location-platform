export type SignalSample = { source: "gps" | "ble" | "wifi" | "uwb"; accuracyM: number; ageSec: number };
export type FusedQuality = "good" | "fair" | "stale" | "unknown";
export function fuseQuality(samples: readonly SignalSample[], staleAfterSec = 60): FusedQuality {
  const fresh = samples.filter((sample) => sample.ageSec <= staleAfterSec && sample.accuracyM >= 0);
  if (!fresh.length) return samples.length ? "stale" : "unknown";
  const best = Math.min(...fresh.map((sample) => sample.accuracyM));
  return best <= 10 ? "good" : best <= 50 ? "fair" : "stale";
}
