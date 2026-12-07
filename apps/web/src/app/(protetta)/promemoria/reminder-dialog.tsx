"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { createPortal } from "react-dom";

import { send } from "@/lib/api";
import { shortTime } from "@/lib/reminders";
import type { Person, Reminder } from "@/lib/types";
import { errorClass, inputClass, secondaryButtonClass } from "@/lib/ui";

const fieldClass = "flex flex-col gap-1.5 text-xs font-semibold text-neutral-600";

// The reminder form (ADR-0026), in a dialog: new or to edit. With a date it
// shows up in the calendar; "importante" highlights it.
export default function ReminderDialog({
  people,
  reminder,
  day,
  onClose,
}: {
  people: Person[];
  reminder?: Reminder;
  // The day picked in the calendar, suggested for a new reminder.
  day?: string;
  onClose: () => void;
}) {
  const router = useRouter();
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
    const date = text("due_date");
    const time = text("due_time");
    if (time && !date) return setError("Per mettere l'ora scegli anche la data");
    setBusy(true);
    setError("");
    const body = {
      title: text("title"),
      notes: text("notes") || null,
      due_date: date || null,
      due_time: time || null,
      important: form.get("important") === "on",
      assigned_to_id: text("assigned_to_id") ? Number(text("assigned_to_id")) : null,
    };
    const result = reminder ? await send("PUT", `/api/reminders/${reminder.id}`, body) : await send("POST", "/api/reminders", body);
    setBusy(false);
    if (!result.ok) return setError(result.message);
    router.refresh();
    onClose();
  }

  return createPortal(
    <div className="fixed inset-0 z-[80] flex items-center justify-center bg-black/50 p-4 backdrop-blur-[2px]" onClick={onClose}>
      <form
        role="dialog"
        aria-modal="true"
        aria-labelledby="promemoria-titolo"
        onSubmit={submit}
        onClick={(event) => event.stopPropagation()}
        className="max-h-[calc(100dvh-32px)] w-full max-w-lg space-y-4 overflow-y-auto rounded-2xl border border-neutral-200/80 bg-white p-5 shadow-xl sm:p-6"
      >
        <div>
          <p className="section-kicker">Promemoria</p>
          <h2 id="promemoria-titolo" className="section-title">
            {reminder ? "Modifica il promemoria" : "Nuovo promemoria"}
          </h2>
        </div>

        <label className={fieldClass}>
          Cosa fare
          <input name="title" required maxLength={200} autoFocus defaultValue={reminder?.title} placeholder="Es. rinnovare l'assicurazione" className={inputClass} />
        </label>

        {/* The date needs more room than the time: half each, on the phone
            "gg/mm/aaaa" ended up under the calendar icon (ADR-0023). */}
        <div className="grid grid-cols-[minmax(0,3fr)_minmax(0,2fr)] gap-3 sm:grid-cols-2 sm:gap-4">
          <label className={fieldClass}>
            Data (facoltativa)
            <input name="due_date" type="date" defaultValue={reminder ? (reminder.due_date ?? undefined) : day} className={inputClass} />
          </label>
          <label className={fieldClass}>
            Ora (facoltativa)
            <input name="due_time" type="time" defaultValue={shortTime(reminder?.due_time ?? null) || undefined} className={inputClass} />
          </label>
        </div>

        <label className={fieldClass}>
          Per chi
          <select name="assigned_to_id" defaultValue={reminder?.assigned_to?.id ?? ""} className={inputClass}>
            <option value="">Tutti</option>
            {people.map((person) => (
              <option key={person.id} value={person.id}>
                {person.name}
              </option>
            ))}
          </select>
        </label>

        <label className="flex items-start gap-3 rounded-xl border border-neutral-200 p-3 text-sm">
          <input name="important" type="checkbox" defaultChecked={reminder?.important} className="mt-0.5 h-4 w-4 accent-neutral-950" />
          <span>
            <span className="block font-semibold">Importante</span>
            <span className="block text-xs text-neutral-500">In cima all&apos;elenco e in evidenza sul calendario.</span>
          </span>
        </label>

        <label className={fieldClass}>
          Note (facoltative)
          <textarea name="notes" rows={3} maxLength={2000} defaultValue={reminder?.notes ?? undefined} className={`${inputClass} h-auto py-2`} />
        </label>

        {error && <p className={errorClass}>{error}</p>}
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" onClick={onClose} className={secondaryButtonClass}>
            Annulla
          </button>
          <button type="submit" disabled={busy} className="primary-button">
            {busy ? "Attendi…" : reminder ? "Salva" : "Aggiungi"}
          </button>
        </div>
      </form>
    </div>,
    document.body,
  );
}
