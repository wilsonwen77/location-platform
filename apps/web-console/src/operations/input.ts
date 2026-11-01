export type AssetPair = [string, string];
export function parseAssetPairs(text: string): AssetPair[] {
  const rows = text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  const pairs = rows.map((line) => line.split(",").map((part) => part.trim()));
  if (pairs.some((pair) => pair.length !== 2 || !pair[0] || !pair[1])) throw new Error("資產資料格式應為 asset_uuid,zone_uuid，每行一筆");
  if (new Set(pairs.map((pair) => pair[0])).size !== pairs.length) throw new Error("資產 UUID 不可重複");
  return pairs as AssetPair[];
}
export function parseHandoverItems(text: string): Array<Record<string, unknown>> {
  if (!text.trim()) return [];
  const value: unknown = JSON.parse(text);
  if (!Array.isArray(value) || value.some((item) => !item || typeof item !== "object" || typeof (item as Record<string, unknown>).asset_id !== "string")) throw new Error("交接項目必須是含 asset_id 的 JSON 陣列");
  return value as Array<Record<string, unknown>>;
}
