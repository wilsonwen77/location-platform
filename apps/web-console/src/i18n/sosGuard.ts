import type { CommonKey } from "./catalog.ts";

export const SOS_PROTECTED_KEYS: readonly CommonKey[] = [
  "sos.alert.title",
  "sos.alert.body",
  "sos.confirm.send",
];

export class SosOverrideError extends Error {
  readonly key: CommonKey;
  constructor(key: CommonKey) {
    super(`[i18n/sos] SOS protected key "${key}" cannot be tenant-overridden`);
    this.name = "SosOverrideError";
    this.key = key;
  }
}

export function isSosProtected(key: CommonKey): boolean {
  return SOS_PROTECTED_KEYS.includes(key);
}

export function assertNoSosOverride(overrides: Partial<Record<CommonKey, string>>): void {
  for (const key of SOS_PROTECTED_KEYS) {
    if (Object.prototype.hasOwnProperty.call(overrides, key)) {
      throw new SosOverrideError(key);
    }
  }
}
