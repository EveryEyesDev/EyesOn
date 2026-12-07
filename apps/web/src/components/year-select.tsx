"use client";

// The year picker from the design prototype (ADR-0023): "Anno 2026 ▾" in the
// page header, with the app's own menu. Changing year reloads the page right
// away with the new year in the URL, keeping the other filters (and going back
// to the first page of the list).
import { useRouter } from "next/navigation";

import Dropdown, { yearOptions } from "./dropdown";

export default function YearSelect({
  value,
  keep = {},
  name = "anno",
  label = "Anno",
}: {
  value: number;
  // The other page parameters not to lose (e.g. the search).
  keep?: Record<string, string | undefined>;
  name?: string;
  label?: string;
}) {
  const router = useRouter();

  function change(year: string) {
    const query = new URLSearchParams();
    for (const [key, v] of Object.entries(keep)) if (v) query.set(key, v);
    query.set(name, year);
    router.push(`?${query.toString()}`);
  }

  return <Dropdown label={label} value={String(value)} options={yearOptions()} onChange={change} ariaLabel="Anno" />;
}
