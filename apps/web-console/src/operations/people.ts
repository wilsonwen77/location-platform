export type PersonOption = { id: string; display_name: string; roles?: string[]; site_ids?: string[] };
export function filterPeople(people: readonly PersonOption[], query: string, siteId: string): PersonOption[] {
  const needle = query.trim().toLowerCase();
  return people.filter((person) => (!siteId || person.site_ids?.includes(siteId)) && (!needle || `${person.display_name} ${person.id}`.toLowerCase().includes(needle)));
}
