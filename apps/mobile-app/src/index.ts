// React Native / Expo App 進入點 shell。PLATFORM-T01 只保留可建置的空殼。
// Expo SDK 57 development build、GPS、BLE 與 SOS 離線佇列由 PLATFORM-T10 施工。
// 原生能力一律包在 port 後面：LocationPort / BleScannerPort / MotionSensorPort /
// LocalQueuePort / HapticsPort（藍圖 02 §4），本輪不實作。
export const appName = "location-mobile-app";
export function bootstrap(): string {
  return appName;
}

export * from "./platform/contracts";
export * from "./features/location/service";
export * from "./features/sos/queue";
export * from "./features/location/fusion";
export * from "./features/ble/binding";
export * from "./features/sos/policy";
export * from "./features/device/state";
export * from "./features/sos/status";
export * from "./features/location/labels";
export * from "./features/ble/status";
export * from "./platform/memory-queue";
export * from "./platform/durable-queue";
export * from "./platform/sensors";
