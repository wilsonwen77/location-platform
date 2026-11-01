import type { BleScannerPort, LocationPort, PermissionState } from "./contracts";

export function createSimulatedLocation(permission: PermissionState = "granted"): LocationPort {
  return {
    permission: async () => permission,
    read: async () => ({ latitude: 25.033, longitude: 121.565, accuracyM: 12, evidence: "simulated" as const }),
  };
}

export function createSimulatedBle(): BleScannerPort {
  return { bindMac: async (mac) => ({ mac: mac.trim().toUpperCase(), evidence: "simulated" as const }) };
}
