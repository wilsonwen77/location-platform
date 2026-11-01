export type RetryDecision = "retry" | "dead_letter" | "drop";
export function sosRetryDecision(attempts: number, online: boolean): RetryDecision {
  if (attempts < 0) throw new Error("SOS_ATTEMPTS_INVALID");
  if (online) return "retry";
  return attempts >= 5 ? "dead_letter" : "retry";
}
