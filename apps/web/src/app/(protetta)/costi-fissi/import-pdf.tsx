"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { createPortal } from "react-dom";

import Icon from "@/components/icons";
import { send } from "@/lib/api";
import { formatDate, formatEuro } from "@/lib/format";
import type { CostCategory, CostImportItem } from "@/lib/types";
import { errorClass, inputClass, secondaryButtonClass } from "@/lib/ui";

const MAX_BYTES = 5 * 1024 * 1024;
const NEW = "nuova";
const fieldClass = "flex flex-col gap-1.5 text-xs font-semibold text-neutral-600";

function readAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1] ?? "");
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

type Choice = { selected: boolean; description: string };

// "Importa busta paga o F24" (ADR-0022). The PDF is read on the server and not
// stored: first you see what is inside, then you pick each cost's name and
// group, and only then it is created. The same document never goes in twice.
export function ImportPdf({ categories }: { categories: CostCategory[] }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className={secondaryButtonClass}>
        <Icon name="cartella" size={16} />
        Busta paga o F24
      </button>
      {open && <ImportDialog categories={categories} onClose={() => setOpen(false)} />}
    </>
  );
}

function ImportDialog({ categories, onClose }: { categories: CostCategory[]; onClose: () => void }) {
  const router = useRouter();
  const [file, setFile] = useState<{ name: string; data: string } | null>(null);
  const [items, setItems] = useState<CostImportItem[] | null>(null);
  const [choices, setChoices] = useState<Choice[]>([]);
  const personal = categories.find((c) => c.name.toLowerCase() === "personale");
  const [category, setCategory] = useState(personal ? String(personal.id) : NEW);
  const [newCategory, setNewCategory] = useState("Personale");
  // The cost month: one for the whole file (a payroll book covers one month, an
  // F24 is one form). If the file has different months, each keeps its own.
  const [month, setMonth] = useState("");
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

  async function read(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const picked = new FormData(event.currentTarget).get("file");
    if (!(picked instanceof File) || picked.size === 0) return;
    if (picked.size > MAX_BYTES) return setError("Il file supera i 5 MB");
    setBusy(true);
    setError("");
    const data = await readAsBase64(picked);
    const result = await send<CostImportItem[]>("POST", "/api/costs/imports/preview", {
      filename: picked.name,
      content_base64: data,
    });
    setBusy(false);
    if (!result.ok) return setError(result.message);
    setFile({ name: picked.name, data });
    setItems(result.data);
    setChoices(result.data.map((item) => ({ selected: !item.imported, description: item.description })));
    setMonth(result.data[0]?.month ?? "");
  }

  function change(index: number, patch: Partial<Choice>) {
    setChoices((current) => current.map((choice, i) => (i === index ? { ...choice, ...patch } : choice)));
  }

  async function save() {
    if (!file || !items) return;
    const picked = choices.map((choice, index) => ({ ...choice, index })).filter((choice) => choice.selected);
    if (picked.length === 0) return setError("Scegli almeno un costo da importare");
    if (picked.some((choice) => !choice.description.trim())) return setError("Dai un nome a ogni costo");
    if (category === NEW && !newCategory.trim()) return setError("Scrivi il nome del gruppo");
    if (oneMonth && !month) return setError("Scegli il mese");
    setBusy(true);
    setError("");
    const result = await send<{ created: number }>("POST", "/api/costs/imports", {
      filename: file.name,
      content_base64: file.data,
      items: picked.map((choice) => ({
        index: choice.index,
        description: choice.description.trim(),
        month: oneMonth ? month : items[choice.index].month,
        category_id: category === NEW ? null : Number(category),
        category_name: category === NEW ? newCategory.trim() : null,
      })),
    });
    setBusy(false);
    if (!result.ok) return setError(result.message);
    router.refresh();
    onClose();
  }

  const selected = choices.filter((choice) => choice.selected).length;
  const oneMonth = new Set((items ?? []).map((item) => item.month)).size === 1;
  const total = (items ?? []).reduce((sum, item, i) => sum + (choices[i]?.selected ? Number(item.amount) : 0), 0);

  return createPortal(
    <div className="fixed inset-0 z-[80] flex touch-none items-center justify-center overscroll-none bg-black/50 p-3 backdrop-blur-[2px] sm:p-4" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="importa-titolo"
        onClick={(event) => event.stopPropagation()}
        className="max-h-[calc(100dvh-24px)] w-full max-w-lg touch-auto space-y-3 overflow-y-auto overscroll-contain rounded-2xl border border-neutral-200/80 bg-white p-4 shadow-xl sm:max-h-[calc(100dvh-32px)] sm:space-y-4 sm:p-6"
      >
        <div>
          <p className="section-kicker">Costi fissi</p>
          <h2 id="importa-titolo" className="section-title">
            Importa busta paga o F24
          </h2>
        </div>

        {!items ? (
          <form onSubmit={read} className="space-y-3">
            <p className="text-xs text-neutral-500">
              Il PDF del Libro unico (anche con più persone) o del modello F24. Dalla busta paga si prende il netto del mese, dall&apos;F24
              il saldo finale: insieme fanno il costo del personale, senza contare niente due volte. Il file non viene salvato.
            </p>
            <input name="file" type="file" accept=".pdf,application/pdf" required className={`${inputClass} py-2`} />
            {error && <p className={errorClass}>{error}</p>}
            <div className="flex flex-wrap justify-end gap-2">
              <button type="button" onClick={onClose} className={secondaryButtonClass}>
                Annulla
              </button>
              <button type="submit" disabled={busy} className="primary-button">
                {busy ? "Lettura…" : "Leggi il PDF"}
              </button>
            </div>
          </form>
        ) : (
          <>
            <ul className="space-y-2">
              {items.map((item, i) => {
                const choice = choices[i];
                return (
                  <li
                    key={item.index}
                    className={`rounded-xl border p-3 ${item.imported ? "border-neutral-200 bg-neutral-50 opacity-70" : choice.selected ? "border-neutral-900" : "border-neutral-200"}`}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <label className="flex min-w-0 items-start gap-2">
                        <input
                          type="checkbox"
                          checked={choice.selected}
                          disabled={item.imported}
                          onChange={(event) => change(i, { selected: event.target.checked })}
                          className="mt-0.5 size-4 shrink-0 accent-neutral-900"
                        />
                        <span className="min-w-0">
                          <strong className="block truncate text-sm text-neutral-900">{item.kind === "f24" ? "Modello F24" : item.person}</strong>
                          <small className="block text-[11px] text-neutral-500">
                            {item.kind === "f24" && item.due_date ? `Scade il ${formatDate(item.due_date)} · ` : "Busta paga · "}
                            {item.month_label}
                          </small>
                        </span>
                      </label>
                      <strong className="shrink-0 text-sm tabular-nums text-neutral-900">{formatEuro(item.amount)}</strong>
                    </div>
                    {item.details.length > 0 && (
                      <p className="mt-1.5 text-[11px] text-neutral-500">
                        {item.details.map((d) => `${d.label} ${formatEuro(d.amount)}`).join(" · ")}
                      </p>
                    )}
                    {item.imported && <p className="mt-1.5 text-[11px] font-semibold text-neutral-600">Già importato.</p>}
                    {item.warning && <p className="mt-1.5 rounded-lg bg-amber-50 px-2 py-1.5 text-[11px] text-amber-800">{item.warning}</p>}
                    {choice.selected && (
                      <label className={`${fieldClass} mt-2`}>
                        Nome del costo
                        <input
                          value={choice.description}
                          maxLength={200}
                          onChange={(event) => change(i, { description: event.target.value })}
                          className={inputClass}
                        />
                      </label>
                    )}
                  </li>
                );
              })}
            </ul>

            <div className="grid grid-cols-2 gap-3">
              {oneMonth && (
                <label className={fieldClass}>
                  Mese del costo
                  <input type="month" value={month} required onChange={(event) => setMonth(event.target.value)} className={inputClass} />
                </label>
              )}
              <label className={`${fieldClass} ${oneMonth ? "" : "col-span-2"}`}>
                Gruppo di costo
                <select value={category} onChange={(event) => setCategory(event.target.value)} className={inputClass}>
                  {categories.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                  <option value={NEW}>+ Nuovo gruppo…</option>
                </select>
              </label>
              {category === NEW && (
                <label className={`${fieldClass} col-span-2`}>
                  Nome del nuovo gruppo
                  <input value={newCategory} maxLength={80} onChange={(event) => setNewCategory(event.target.value)} className={inputClass} />
                </label>
              )}
            </div>
            <p className="text-[11px] text-neutral-500">
              Ogni costo cade l&apos;ultimo giorno del mese scelto e pesa sul margine di quel mese. Il pagamento in banca si abbina poi
              dall&apos;estratto conto.
            </p>

            {error && <p className={errorClass}>{error}</p>}
            <div className="flex flex-wrap items-center justify-end gap-2">
              <button type="button" onClick={() => {
                  setItems(null);
                  setError("");
                }} className={secondaryButtonClass}>
                Altro file
              </button>
              <button type="button" onClick={save} disabled={busy || selected === 0} className="primary-button">
                {busy ? "Attendi…" : `Importa ${selected} (${formatEuro(total)})`}
              </button>
            </div>
          </>
        )}
      </div>
    </div>,
    document.body,
  );
}
