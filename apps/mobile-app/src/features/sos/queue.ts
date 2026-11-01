import type { EvidenceLevel, OfflineQueuePort } from "../../platform/contracts";

export type SosEvent = {
  eventType: "sos";
  createdAt: string;
  source: "app_button" | "hardware_button";
  evidence: EvidenceLevel;
};

export async function queueSos(queue: OfflineQueuePort<SosEvent>, source: SosEvent["source"],
  evidence: EvidenceLevel, createdAt = new Date().toISOString()): Promise<SosEvent> {
  const event: SosEvent = { eventType: "sos", createdAt, source, evidence };
  await queue.enqueue(event);
  return event;
}
