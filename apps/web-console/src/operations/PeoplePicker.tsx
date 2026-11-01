import { useMemo, useState } from "react";
import { filterPeople, type PersonOption } from "./people.ts";
export function PeoplePicker({ people, siteId, value, onChange }: { people: PersonOption[]; siteId: string; value: string; onChange: (id: string) => void }) {
  const [query, setQuery] = useState("");
  const options = useMemo(() => filterPeople(people, query, siteId), [people, query, siteId]);
  return <fieldset aria-label="人員選擇器"><legend>選擇接收人</legend><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜尋姓名或 UUID" />{options.map((person) => <label key={person.id}><input type="radio" name="recipient" checked={value === person.id} onChange={() => onChange(person.id)} />{person.display_name}</label>)}</fieldset>;
}
