import type { OfflineQueuePort } from "./contracts";

export class MemoryOfflineQueue<T> implements OfflineQueuePort<T> {
  private readonly values: T[] = [];

  async enqueue(value: T): Promise<void> { this.values.push(value); }

  async pending(): Promise<T[]> { return [...this.values]; }

  async drain(): Promise<T[]> {
    const result = [...this.values];
    this.values.length = 0;
    return result;
  }
}
