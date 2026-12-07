"use client";

import { useRouter } from "next/navigation";
import { useState, type ChangeEvent } from "react";

import { send } from "@/lib/api";
import type { Sector } from "@/lib/types";
import { errorClass, inputClass } from "@/lib/ui";
import { useHydrated } from "@/lib/use-hydrated";

// The operator's sector, chosen once: it applies to their lines that do not
// mention a known brand. It is saved as soon as the choice changes and can be
// changed as often as needed: the system re-reads the lines every time.
export default function OperatorSector({
  counterpartyId,
  sectorId,
  sectors,
}: {
  counterpartyId: number;
  sectorId: number | null;
  sectors: Sector[];
}) {
  const router = useRouter();
  const hydrated = useHydrated();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  async function change(event: ChangeEvent<HTMLSelectElement>) {
    const value = event.target.value;
    setBusy(true);
    setError("");
    setSaved(false);
    const result = await send("PUT", `/api/sectors/operators/${counterpartyId}`, {
      sector_id: value ? Number(value) : null,
    });
    setBusy(false);
    if (!result.ok) {
      setError(result.message);
      return;
    }
    setSaved(true);
    router.refresh();
  }

  return (
    <div>
      <select
        defaultValue={sectorId ?? ""}
        onChange={change}
        disabled={busy || !hydrated}
        aria-label="Merceologia dell'operatore"
        className={`${inputClass} w-60`}
      >
        <option value="">Nessuna (solo dalle insegne)</option>
        {sectors.map((sector) => (
          <option key={sector.id} value={sector.id}>
            {sector.name}
          </option>
        ))}
      </select>
      {busy && <p className="mt-1 text-sm text-neutral-500">Salvataggio…</p>}
      {saved && !busy && (
        <p role="status" className="mt-1 text-sm text-green-800">
          Salvato
        </p>
      )}
      {error && <p className={errorClass}>{error}</p>}
    </div>
  );
}
