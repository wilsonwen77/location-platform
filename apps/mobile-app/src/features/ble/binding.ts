export function normalizeBleMac(mac: string): string {
  const normalized = mac.trim().toUpperCase().replaceAll("-", ":");
  if (!/^([0-9A-F]{2}:){5}[0-9A-F]{2}$/.test(normalized)) throw new Error("BLE_MAC_INVALID");
  return normalized;
}
export async function bindBleMac(scanner: { bindMac(mac: string): Promise<{ mac: string; evidence: "simulated" | "hardwareVerified" }> }, mac: string) {
  return scanner.bindMac(normalizeBleMac(mac));
}
