import { useEffect, useState } from "react";
import { listAssets, type OperationApiOptions } from "./api.ts";
export function AssetPicker({ options, value, onChange }: { options: OperationApiOptions; value: string[]; onChange: (ids: string[]) => void }) {
  const [items, setItems] = useState<Array<Record<string, unknown>>>([]);
  const [query, setQuery] = useState("");
  useEffect(() => { let active = true; void listAssets(options, query).then((data) => { if (active) setItems(data.items ?? []); }).catch(() => { if (active) setItems([]); }); return () => { active = false; }; }, [options.siteId, options.token, query]);
  return <fieldset aria-label="資產選擇器"><legend>選擇資產</legend><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜尋資產" />{items.map((item) => { const id = String(item.id ?? ""); return <label key={id}><input type="checkbox" checked={value.includes(id)} onChange={() => onChange(value.includes(id) ? value.filter((current) => current !== id) : [...value, id])} />{String(item.name ?? item.code ?? id)}</label>; })}</fieldset>;
}
