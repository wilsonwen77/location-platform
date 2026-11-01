import type { DurableQueueStorage, OfflineQueuePort } from "./contracts";

export class DurableOfflineQueue<T> implements OfflineQueuePort<T> {
  private readonly storage: DurableQueueStorage<T>;
  private readonly key: string;

  constructor(storage: DurableQueueStorage<T>, key: string) {
    this.storage = storage;
    this.key = key;
  }

  async enqueue(value: T): Promise<void> {
    const values = await this.storage.read(this.key);
    await this.storage.write(this.key, [...values, value]);
  }

  async pending(): Promise<T[]> { return [...await this.storage.read(this.key)]; }

  async drain(): Promise<T[]> {
    const values = await this.pending();
    await this.storage.write(this.key, []);
    return values;
  }
}
