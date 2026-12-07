"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { createPortal } from "react-dom";

import { send } from "@/lib/api";
import { FREQUENCIES } from "@/lib/costs";
import type { CostCategory, CostKind, FixedCost } from "@/lib/types";
import { errorClass, inputClass, secondaryButtonClass } from "@/lib/ui";

const NEW = "nuova";
const fieldClass = "flex flex-col gap-1.5 text-xs font-semibold text-neutral-600";

// The fixed cost form (ADR-0022), in a dialog: new or to edit. The category is
// picked from the list or created by typing its name; the backend reuses the
// one with the same name instead of duplicating it.
export default function CostDialog({
  categories,
  cost,
  onClose,
}: {
  categories: CostCategory[];
  cost?: FixedCost;
  onClose: () => void;
}) {
  const router = useRouter();
  const [kind, setKind] = useState<CostKind>(cost?.kind ?? "ricorrente");
  const [category, setCategory] = useState(cost ? String(cost.category_id) : categories.length ? String(categories[0].id) : NEW);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    document.addEventListener("keydown", onKey);
    document.body.classList.add("sheet-open");
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.classList.remove("sheet-open");
    };
  }, [onClose]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name) ?? "").trim();
    const start = text(kind === "ricorrente" ? "start_date" : "date");
    const end = kind === "ricorrente" ? text("end_date") : "";
    const newName = text("category_name");
    // The same checks as the backend, with clear messages before sending.
    if (category === NEW && !newName) return setError("Scrivi il nome della nuova categoria");
    if (!start) return setError(kind === "ricorrente" ? "Scegli da quando parte" : "Scegli la data");
    if (end && end < start) return setError("La fine viene prima dell'inizio");
    setBusy(true);
    setError("");
    const body = {
      description: text("description"),
      amount: text("amount").replace(",", "."),
      category_id: category === NEW ? null : Number(category),
      category_name: category === NEW ? newName : null,
      kind,
      frequency: kind === "ricorrente" ? text("frequency") : null,
      start_date: start,
      end_date: end || null,
      notes: text("notes") || null,
    };
    const result = cost ? await send("PUT", `/api/costs/${cost.id}`, body) : await send("POST", "/api/costs", body);
    setBusy(false);
    if (!result.ok) return setError(result.message);
    router.refresh();
    onClose();
  }

  return createPortal(
    <div className="fixed inset-0 z-[80] flex items-center justify-center bg-black/50 p-3 backdrop-blur-[2px] sm:p-4" onClick={onClose}>
      <form
        role="dialog"
        aria-modal="true"
        aria-labelledby="costo-titolo"
        onSubmit={submit}
        onClick={(event) => event.stopPropagation()}
        className="max-h-[calc(100dvh-24px)] w-full max-w-lg space-y-3 overflow-y-auto rounded-2xl border border-neutral-200/80 bg-white p-4 shadow-xl sm:max-h-[calc(100dvh-32px)] sm:space-y-4 sm:p-6"
      >
        <div>
          <p className="section-kicker">Costi fissi</p>
          <h2 id="costo-titolo" className="section-title">
            {cost ? "Modifica il costo" : "Nuovo costo"}
          </h2>
        </div>

        <label className={fieldClass}>
          Descrizione
          <input name="description" required maxLength={200} defaultValue={cost?.description} placeholder="Es. stipendi, affitto ufficio" className={inputClass} />
        </label>

        {/* On the phone short fields sit in pairs: the dialog fits the screen
            without scrolling (ADR-0023). */}
        <div className="grid grid-cols-2 gap-3 sm:gap-4">
          <label className={fieldClass}>
            Importo (€)
            <input name="amount" required inputMode="decimal" type="number" min="0.01" step="0.01" defaultValue={cost ? Number(cost.amount) : undefined} className={inputClass} />
          </label>
          <label className={fieldClass}>
            Categoria
            <select value={category} onChange={(event) => setCategory(event.target.value)} className={inputClass}>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
              <option value={NEW}>+ Nuova categoria…</option>
            </select>
          </label>
        </div>
        {category === NEW && (
          <label className={fieldClass}>
            Nome della nuova categoria
            <input name="category_name" maxLength={80} autoFocus placeholder="Es. Personale, Ufficio, Consulenze" className={inputClass} />
          </label>
        )}

        <fieldset className="space-y-2">
          <legend className="mb-1.5 text-xs font-semibold text-neutral-600">Tipo di costo</legend>
          <div className="grid grid-cols-2 gap-2">
            {(
              [
                ["ricorrente", "Ricorrente", "Si ripete, da una data a un'altra"],
                ["occasionale", "Occasionale", "Una volta sola"],
              ] as const
            ).map(([value, label, help]) => (
              <button
                key={value}
                type="button"
                aria-pressed={kind === value}
                onClick={() => setKind(value)}
                className={`rounded-xl border px-3 py-2.5 text-left transition-colors ${
                  kind === value ? "border-neutral-950 bg-neutral-950 text-white" : "border-neutral-200 bg-white text-neutral-700 hover:border-neutral-400"
                }`}
              >
                <span className="block text-sm font-semibold">{label}</span>
                <span className={`block text-[11px] ${kind === value ? "text-neutral-300" : "text-neutral-500"}`}>{help}</span>
              </button>
            ))}
          </div>
        </fieldset>

        {kind === "ricorrente" ? (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 sm:gap-4">
            <label className={`${fieldClass} col-span-2 sm:col-span-1`}>
              Frequenza
              <select name="frequency" defaultValue={cost?.frequency ?? "mensile"} className={inputClass}>
                {FREQUENCIES.map((f) => (
                  <option key={f.value} value={f.value}>
                    {f.label}
                  </option>
                ))}
              </select>
            </label>
            <label className={fieldClass}>
              Dal
              <input name="start_date" type="date" required defaultValue={cost?.start_date} className={inputClass} />
            </label>
            <label className={fieldClass}>
              Al (facoltativo)
              <input name="end_date" type="date" defaultValue={cost?.end_date ?? undefined} className={inputClass} />
            </label>
          </div>
        ) : (
          <label className={fieldClass}>
            Data
            <input name="date" type="date" required defaultValue={cost?.kind === "occasionale" ? cost.start_date : undefined} className={inputClass} />
          </label>
        )}
        {kind === "ricorrente" && (
          <p className="-mt-2 text-[11px] text-neutral-500">
            Cade il giorno di inizio e poi ogni mese (o 2, 3, 6, 12), fino alla fine. Senza fine continua.
          </p>
        )}

        <label className={fieldClass}>
          Note (facoltative)
          <textarea name="notes" rows={2} maxLength={2000} defaultValue={cost?.notes ?? undefined} className={`${inputClass} h-auto py-2`} />
        </label>

        {error && <p className={errorClass}>{error}</p>}
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" onClick={onClose} className={secondaryButtonClass}>
            Annulla
          </button>
          <button type="submit" disabled={busy} className="primary-button">
            {busy ? "Attendi…" : cost ? "Salva" : "Aggiungi"}
          </button>
        </div>
      </form>
    </div>,
    document.body,
  );
}
