export type CsvRow = Record<string, string>;

function splitCsvRecords(text: string): string[][] {
  const source = text.replace(/^\uFEFF/, "");
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
  let quoted = false;
  for (let i = 0; i < source.length; i += 1) {
    const ch = source[i];
    if (quoted) {
      if (ch === '"' && source[i + 1] === '"') { field += '"'; i += 1; }
      else if (ch === '"') quoted = false;
      else field += ch;
    } else if (ch === '"' && field.length === 0) quoted = true;
    else if (ch === ",") { row.push(field); field = ""; }
    else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && source[i + 1] === "\n") i += 1;
      row.push(field); field = "";
      if (row.some((value) => value.length > 0)) rows.push(row);
      row = [];
    } else field += ch;
  }
  if (quoted) throw new Error("CSV 引號未關閉");
  if (field.length > 0 || row.length > 0) {
    row.push(field);
    if (row.some((value) => value.length > 0)) rows.push(row);
  }
  return rows;
}

export function parseCsv(text: string): CsvRow[] {
  const rows = splitCsvRecords(text);
  if (rows.length === 0) return [];
  const headers = rows[0]!.map((header) => header.trim());
  if (headers.some((header) => !header)) throw new Error("CSV 欄位名稱不可空白");
  if (new Set(headers).size !== headers.length) throw new Error("CSV 欄位名稱不可重複");
  return rows.slice(1).map((values, index) => {
    if (values.length !== headers.length) throw new Error(`CSV 第 ${index + 2} 列欄位數不符`);
    return Object.fromEntries(headers.map((header, i) => [header, values[i] ?? ""])) as CsvRow;
  });
}

export function requireCsvColumns(rows: readonly CsvRow[], required: readonly string[]): void {
  const headers = rows.length > 0 ? Object.keys(rows[0]!) : [];
  const missing = required.filter((column) => !headers.includes(column));
  if (missing.length > 0) throw new Error(`CSV 缺少必要欄位：${missing.join("、")}`);
}

export interface CsvKeyInspection {
  missingRows: number[];
  duplicateValues: string[];
}

export interface CsvRowClassification {
  createRows: number[];
  updateRows: number[];
  invalidRows: number[];
}

export function inspectCsvKey(rows: readonly CsvRow[], key: string): CsvKeyInspection {
  const seen = new Set<string>();
  const duplicates = new Set<string>();
  const missingRows: number[] = [];
  rows.forEach((row, index) => {
    const value = row[key]?.trim() ?? "";
    if (!value) { missingRows.push(index + 2); return; }
    if (seen.has(value)) duplicates.add(value);
    seen.add(value);
  });
  return { missingRows, duplicateValues: [...duplicates].sort() };
}

export function classifyCsvRows(
  rows: readonly CsvRow[],
  key: string,
  existingKeys: ReadonlySet<string>,
): CsvRowClassification {
  const occurrences = new Map<string, number[]>();
  rows.forEach((row, index) => {
    const value = row[key]?.trim() ?? "";
    if (!value) return;
    occurrences.set(value, [...(occurrences.get(value) ?? []), index + 2]);
  });
  const duplicateRows = new Set([...occurrences.values()].filter((indexes) => indexes.length > 1).flat());
  const result: CsvRowClassification = { createRows: [], updateRows: [], invalidRows: [] };
  rows.forEach((row, index) => {
    const rowNumber = index + 2;
    const value = row[key]?.trim() ?? "";
    if (!value || duplicateRows.has(rowNumber)) result.invalidRows.push(rowNumber);
    else if (existingKeys.has(value)) result.updateRows.push(rowNumber);
    else result.createRows.push(rowNumber);
  });
  return result;
}

function csvCell(value: unknown): string {
  const text = value == null ? "" : String(value);
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
}

export function serializeCsv(rows: readonly Record<string, unknown>[], columns?: readonly string[]): string {
  const keys = columns ? [...columns] : [...new Set(rows.flatMap((row) => Object.keys(row)))];
  if (keys.length === 0) return "";
  const lines = [keys.map(csvCell).join(",")];
  for (const row of rows) lines.push(keys.map((key) => csvCell(row[key])).join(","));
  return `${lines.join("\r\n")}\r\n`;
}
