"use client";

import { useRouter } from "next/navigation";
import { useState, type ChangeEvent } from "react";

import { send } from "@/lib/api";
import type { Center, FicCategory } from "@/lib/types";
import { errorClass, inputClass } from "@/lib/ui";
import { useHydrated } from "@/lib/use-hydrated";

// The center of a FIC category, chosen once. Three options:
// - automatic: the system uses the center the category names, if there is only
//   one;
// - a center: for generic categories ("locazioni") or ones with two centers;
// - no center: the category does not say where ("presidio").
// It only applies to documents whose text names no center (ADR-0007).
export default function CategoryChoice({ item, centers }: { item: FicCategory; centers: Center[] }) {
  const router = useRouter();
  const hydrated = useHydrated();
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState("");
  const current = item.choice === "center" ? String(item.shopping_center_id) : item.choice;
  const automatic = item.suggested
    ? `Automatico: ${item.suggested}`
    : item.ambiguous.length > 0
      ? `Automatico: nessuno (nomina ${item.ambiguous.join(" e ")})`
      : "Automatico: nessun centro trovato";

  async function change(event: ChangeEvent<HTMLSelectElement>) {
    const value = event.target.value;
    const isCenter = value !== "auto" && value !== "none";
    setBusy(true);
    setSaved(false);
    setError("");
    const result = await send("PUT", "/api/attribution/categories", {
      category: item.category,
      choice: isCenter ? "center" : value,
      shopping_center_id: isCenter ? Number(value) : null,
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
        defaultValue={current}
        onChange={change}
        disabled={busy || !hydrated}
        aria-label={`Centro della categoria ${item.category}`}
        className={`${inputClass} w-72`}
      >
        <option value="auto">{automatic}</option>
        <option value="none">Non indica un centro</option>
        {centers.map((center) => (
          <option key={center.id} value={center.id}>
            {center.name}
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
