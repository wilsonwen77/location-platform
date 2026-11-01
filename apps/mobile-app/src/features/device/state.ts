export type DeviceState = "online" | "offline" | "sleeping" | "waking" | "unknown";
export function deviceStateLabel(state: DeviceState): string { return { online: "在線", offline: "離線", sleeping: "休眠", waking: "喚醒中", unknown: "未知" }[state]; }
