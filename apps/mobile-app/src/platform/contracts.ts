export type EvidenceLevel = "simulated" | "hardwareVerified";

export type PermissionState = "unknown" | "granted" | "denied";

export type LocationPort = {
  permission(): Promise<PermissionState>;
  read(): Promise<{ latitude: number; longitude: number; accuracyM: number; evidence: EvidenceLevel }>;
};

export type BleScannerPort = {
  bindMac(mac: string): Promise<{ mac: string; evidence: EvidenceLevel }>;
};

export type OfflineQueuePort<T> = {
  enqueue(value: T): Promise<void>;
  pending(): Promise<T[]>;
};

export type DurableQueueStorage<T> = {
  read(key: string): Promise<T[]>;
  write(key: string, values: T[]): Promise<void>;
};
