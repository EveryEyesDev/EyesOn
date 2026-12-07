"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { createPortal } from "react-dom";

import { send } from "@/lib/api";
import { formatDate, formatEuro } from "@/lib/format";
import type { BankMovement, CostCategory } from "@/lib/types";
import { errorClass, inputClass, secondaryButtonClass } from "@/lib/ui";

const NEW = "nuova";
const fieldClass = "flex flex-col gap-1.5 text-xs font-semibold text-neutral-600";

// A one-off cost born from the movement and already matched (ADR-0022): same
// amount and same date, only description and category are chosen. It weighs on
// the month margin; unlinking the movement makes it disappear.
export default function OccasionalCostDialog({
  movement,
  categories,
  warning,
  onClose,
}: {
  movement: BankMovement;
  categories: CostCategory[];
  warning: string | null;
  onClose: () => void;
}) {
  const router = useRouter();
  const bank = categories.find((c) => /banc/i.test(c.name));
  // Expenses without an invoice are almost always bank charges: if the category
  // does not exist yet, creating it is offered, name included.
  const [category, setCategory] = useState(bank ? String(bank.id) : NEW);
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
    const name = String(form.get("category_name") ?? "").trim();
    if (category === NEW && !name) return setError("Scrivi il nome della nuova categoria");
    setBusy(true);
    setError("");
    const result = await send("POST", `/api/bank/movements/${movement.id}/occasional-cost`, {
      description: String(form.get("description") ?? "").trim(),
      category_id: category === NEW ? null : Number(category),
      category_name: category === NEW ? name : null,
    });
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
        aria-labelledby="occasionale-titolo"
        onSubmit={submit}
        onClick={(event) => event.stopPropagation()}
        className="w-full max-w-md space-y-3 rounded-2xl border border-neutral-200/80 bg-white p-5 shadow-xl sm:p-6"
      >
        <div>
          <p className="section-kicker">
            Costo occasionale · {formatEuro(Math.abs(Number(movement.amount)))} · {formatDate(movement.booking_date)}
          </p>
          <h2 id="occasionale-titolo" className="section-title">
            Nuovo costo dal movimento
          </h2>
        </div>
        <label className={fieldClass}>
          Descrizione
          <input name="description" required maxLength={200} defaultValue={movement.description.slice(0, 200)} className={inputClass} />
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
        {category === NEW && (
          <label className={fieldClass}>
            Nome della nuova categoria
            <input name="category_name" maxLength={80} defaultValue="Spese bancarie" className={inputClass} />
          </label>
        )}
        <p className="text-xs text-neutral-500">Pesa sul margine di{" "}
          {new Date(`${movement.booking_date}T00:00:00`).toLocaleDateString("it-IT", { month: "long", year: "numeric" })}. Sciogliendo il movimento, il costo sparisce.</p>
        {warning && <p className="rounded-xl bg-neutral-100 p-3 text-xs text-neutral-800">{warning}</p>}
        {error && <p className={errorClass}>{error}</p>}
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" onClick={onClose} className={secondaryButtonClass}>
            Annulla
          </button>
          <button type="submit" disabled={busy} className="primary-button">
            {busy ? "Attendi…" : "Crea e abbina"}
          </button>
        </div>
      </form>
    </div>,
    document.body,
  );
}
