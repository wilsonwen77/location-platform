// Thin façade over the generated TypeScript surface.
// Business logic lives downstream; here we only re-export the deterministic
// client surface produced by platform/scripts/generate-contracts.py so that
// consumers can `import { ErrorCode, EventEnvelope, Base_Asset, ... }` from
// a single entry point.
export const packageName = "@location/api-client-ts";
export * from "./generated/index.js";
