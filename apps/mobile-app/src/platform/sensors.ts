import type { EvidenceLevel } from "./contracts.ts";

export type SignalReading = { source: "wifi" | "uwb"; value: number; unit: string; observedAt: string; evidence: EvidenceLevel };
export type WifiScannerPort = { scan(): Promise<SignalReading[]> };
export type UwbRangingPort = { range(tagId: string): Promise<SignalReading> };
export type GatewayPort = { publish(readings: SignalReading[]): Promise<{ accepted: boolean; evidence: EvidenceLevel }> };

export function requireHardwareEvidence(readings: readonly SignalReading[]): SignalReading[] {
  return readings.filter((reading) => reading.evidence === "hardwareVerified");
}
