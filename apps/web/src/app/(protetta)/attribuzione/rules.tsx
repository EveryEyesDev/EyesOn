"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { send } from "@/lib/api";
import type { Center, Counterparty, CounterpartyRule } from "@/lib/types";
import { buttonClass, errorClass, inputClass, secondaryButtonClass } from "@/lib/ui";
import { useHydrated } from "@/lib/use-hydrated";

// Client/supplier rules chosen from the page (ADR-0007). They usually come from
// "Sempre per questa controparte" in the queue above; from here they can also
// be made for those that need no assignment, because the system already puts
// them on a center but they belong elsewhere (a warehouse rented from a
// center's landlord: overheads, not that center).
const GENERAL = "generali";
// The years for a single-year rule: from the first imported invoices to next
// year.
const THIS_YEAR = new Date().getFullYear();
const YEARS = Array.from({ length: THIS_YEAR - 2024 + 2 }, (_, i) => 2024 + i);

export default function Rules({ rules, parties, centers }: {
  rules: CounterpartyRule[];
  parties: Counterparty[];
  centers: Center[];
}) {
  const router = useRouter();
  const hydrated = useHydrated();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    const result = await send("POST", "/api/attribution/rules", {
      counterparty_id: Number(form.get("party")),
      shopping_center_id: form.get("center") === GENERAL ? null : Number(form.get("center")),
      year: form.get("year") ? Number(form.get("year")) : null,
    });
    setBusy(false);
    if (result.ok) router.refresh();
    else setError(result.message);
  }

  async function remove(id: number) {
    setBusy(true);
    setError("");
    const result = await send("DELETE", `/api/attribution/rules/${id}`);
    setBusy(false);
    if (result.ok) router.refresh();
    else setError(result.message);
  }

  return (
    <details className="mt-8 rounded-2xl border border-line bg-white p-4 sm:p-5">
      <summary className="cursor-pointer text-lg font-semibold">Regole per cliente o fornitore ({rules.length})</summary>
      <p className="mb-4 text-sm text-neutral-500">
        Dove vanno i documenti di un cliente o fornitore quando le righe non citano nessun centro, in tutti gli anni o in uno solo (quella dell&apos;anno vince). &quot;Spese generali&quot; vale anche sopra la categoria di Fatture in Cloud.
      </p>
      <form method="post" onSubmit={save} className="mb-4 flex flex-wrap items-center gap-2">
        <select name="party" required defaultValue="" aria-label="Cliente o fornitore" className={`${inputClass} min-w-0 flex-1 basis-56`}>
          <option value="" disabled>
            Cliente o fornitore…
          </option>
          {parties.map((party) => (
            <option key={party.id} value={party.id}>
              {party.name}
              {party.vat_number ? ` · P.IVA ${party.vat_number}` : ""}
            </option>
          ))}
        </select>
        <select name="center" required defaultValue="" aria-label="Dove va" className={`${inputClass} min-w-0 flex-1 basis-48`}>
          <option value="" disabled>
            Dove va…
          </option>
          <option value={GENERAL}>Spese generali (nessun centro)</option>
          {centers.map((center) => (
            <option key={center.id} value={center.id}>
              {center.name}
            </option>
          ))}
        </select>
        <select name="year" defaultValue="" aria-label="Per quale anno" className={`${inputClass} min-w-0 basis-36`}>
          <option value="">Tutti gli anni</option>
          {YEARS.map((year) => (
            <option key={year} value={year}>
              Solo il {year}
            </option>
          ))}
        </select>
        <button type="submit" disabled={busy || !hydrated} className={buttonClass}>
          Salva regola
        </button>
      </form>
      {error && <p className={`${errorClass} mb-3`}>{error}</p>}
      {rules.length > 0 && (
        <ul className="divide-y divide-line">
          {rules.map((rule) => (
            <li key={rule.id} className="flex items-center gap-3 py-2.5">
              <div className="min-w-0 flex-1">
                <p className="truncate font-semibold">{rule.counterparty}</p>
                <p className="truncate text-sm text-neutral-500">
                  {rule.shopping_center}
                  {rule.year ? ` · solo il ${rule.year}` : ""}
                </p>
              </div>
              <button type="button" disabled={busy || !hydrated} onClick={() => remove(rule.id)} className={secondaryButtonClass}>
                Togli
              </button>
            </li>
          ))}
        </ul>
      )}
    </details>
  );
}
