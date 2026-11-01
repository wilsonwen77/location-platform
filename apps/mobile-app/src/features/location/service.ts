import type { BleScannerPort, LocationPort } from "../../platform/contracts";

export type BoundLocation = {
  mac: string | null;
  latitude: number;
  longitude: number;
  accuracyM: number;
  evidence: "simulated" | "hardwareVerified";
};

export async function readBoundLocation(location: LocationPort, ble: BleScannerPort,
  mac: string | null): Promise<BoundLocation> {
  if (await location.permission() !== "granted") throw new Error("LOCATION_PERMISSION_DENIED");
  const point = await location.read();
  if (point.evidence === "simulated") {
    return { ...point, mac };
  }
  if (mac !== null) {
    const binding = await ble.bindMac(mac);
    return { ...point, mac: binding.mac, evidence: binding.evidence === "hardwareVerified" ? "hardwareVerified" : "simulated" };
  }
  return { ...point, mac };
}
