export type SosQueueStatus = "empty" | "pending" | "retrying" | "blocked";
export function sosQueueStatus(pending: number, attempts: number): SosQueueStatus {
  if (pending <= 0) return "empty";
  if (attempts >= 5) return "blocked";
  return attempts > 0 ? "retrying" : "pending";
}
