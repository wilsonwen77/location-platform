import { useEffect, useMemo, useState } from "react";
import { filterPeople, type PersonOption } from "./people.ts";
import { listPeople, type OperationApiOptions } from "./api.ts";
export function PeoplePicker({ people, options, siteId, value, onChange }: { people?: PersonOption[]; options?: OperationApiOptions; siteId: string; value: string; onChange: (id: string) => void }) {
  const [query, setQuery] = useState("");
  const [remotePeople, setRemotePeople] = useState<PersonOption[]>(people ?? []);
  useEffect(() => { if (!options) return; let active = true; void listPeople(options, query).then((data) => { if (active) setRemotePeople(data.items.map((item) => ({ id: String(item.id ?? ""), display_name: String(item.name ?? item.asset_code ?? item.id ?? ""), site_ids: [siteId] }))); }).catch(() => { if (active) setRemotePeople([]); }); return () => { active = false; }; }, [options?.siteId, options?.token, query, siteId]);
  const filtered = useMemo(() => filterPeople(remotePeople, query, siteId), [remotePeople, query, siteId]);
  return <fieldset aria-label="人員選擇器"><legend>選擇接收人</legend><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜尋姓名或 UUID" />{filtered.map((person) => <label key={person.id}><input type="radio" name="recipient" checked={value === person.id} onChange={() => onChange(person.id)} />{person.display_name}</label>)}</fieldset>;
}
