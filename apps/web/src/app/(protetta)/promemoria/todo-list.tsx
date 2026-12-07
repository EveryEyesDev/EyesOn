"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import Icon from "@/components/icons";
import { send } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/format";
import { shortTime } from "@/lib/reminders";
import type { Person, Reminder } from "@/lib/types";
import { errorClass, inputClass } from "@/lib/ui";

import ReminderDialog from "./reminder-dialog";

// "Nuovo promemoria" in the header and "Aggiungi per questo giorno" under the
// calendar.
export function NewReminder({ people, day, label = "Nuovo promemoria", secondary = false }: { people: Person[]; day?: string; label?: string; secondary?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className={secondary ? "secondary-button" : "primary-button"}>
        <Icon name="piu" size={16} />
        {label}
      </button>
      {open && <ReminderDialog people={people} day={day} onClose={() => setOpen(false)} />}
    </>
  );
}

// The staff to-do list (ADR-0026): items are added on the fly with the field at
// the top, ticked and edited. Whoever wrote them (or an admin) can delete them.
export default function TodoList({ reminders, people, today, done }: { reminders: Reminder[]; people: Person[]; today: string; done: boolean }) {
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<Reminder | null>(null);

  async function quickAdd(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const title = String(data.get("title") ?? "").trim();
    if (!title) return;
    setBusy(true);
    setError("");
    const date = String(data.get("due_date") ?? "");
    const result = await send("POST", "/api/reminders", { title, due_date: date || null });
    setBusy(false);
    if (!result.ok) return setError(result.message);
    form.reset();
    router.refresh();
  }

  async function toggle(reminder: Reminder) {
    setError("");
    const result = await send("POST", `/api/reminders/${reminder.id}/done`, { done: !reminder.done });
    if (result.ok) router.refresh();
    else setError(result.message);
  }

  async function remove(reminder: Reminder) {
    if (!window.confirm(`Cancellare "${reminder.title}"?`)) return;
    const result = await send("DELETE", `/api/reminders/${reminder.id}`);
    if (result.ok) router.refresh();
    else setError(result.message);
  }

  return (
    <div className="space-y-3">
      {!done && (
        <form onSubmit={quickAdd} className="flex flex-wrap gap-2">
          <input name="title" maxLength={200} placeholder="Aggiungi una cosa da fare…" aria-label="Nuova cosa da fare" className={`${inputClass} min-w-0 flex-1 basis-56`} />
          <input name="due_date" type="date" aria-label="Data (facoltativa)" className={`${inputClass} min-w-0 flex-1 sm:w-auto sm:flex-none`} />
          <button type="submit" disabled={busy} className="primary-button">
            Aggiungi
          </button>
        </form>
      )}
      {error && <p className={errorClass}>{error}</p>}
      {reminders.length === 0 ? (
        <p className="py-6 text-center text-sm text-neutral-500">{done ? "Ancora niente di fatto." : "Niente da fare: tutto in ordine."}</p>
      ) : (
        <ul className="divide-y divide-neutral-100">
          {reminders.map((reminder) => {
            const late = !reminder.done && reminder.due_date !== null && reminder.due_date < today;
            return (
              <li key={reminder.id} className="flex items-start gap-3 py-3">
                <button
                  type="button"
                  onClick={() => toggle(reminder)}
                  aria-pressed={reminder.done}
                  aria-label={reminder.done ? `Segna da fare: ${reminder.title}` : `Segna fatto: ${reminder.title}`}
                  className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md border transition-colors ${
                    reminder.done ? "border-neutral-950 bg-neutral-950 text-white" : "border-neutral-300 bg-white text-transparent hover:border-neutral-950 hover:text-neutral-300"
                  }`}
                >
                  <Icon name="spunta" size={15} />
                </button>
                <div className="min-w-0 flex-1">
                  <p className={`text-sm font-semibold break-words ${reminder.done ? "text-neutral-400 line-through" : "text-neutral-950"}`}>{reminder.title}</p>
                  <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-neutral-500">
                    {reminder.important && <span className="status status-dark">Importante</span>}
                    {reminder.due_date && (
                      <span className={late ? "font-semibold text-bad-ink" : ""}>
                        {reminder.due_date === today ? "oggi" : formatDate(reminder.due_date)}
                        {reminder.due_time && ` alle ${shortTime(reminder.due_time)}`}
                        {late && " · in ritardo"}
                      </span>
                    )}
                    <span>per {reminder.assigned_to?.name ?? "tutti"}</span>
                    {reminder.done && reminder.done_by && reminder.done_at && (
                      <span>
                        fatto da {reminder.done_by} il {formatDateTime(reminder.done_at)}
                      </span>
                    )}
                  </div>
                  {reminder.notes && <p className="mt-1 text-xs break-words whitespace-pre-line text-neutral-600">{reminder.notes}</p>}
                </div>
                <div className="flex shrink-0 gap-1">
                  {!reminder.done && (
                    <button type="button" onClick={() => setEditing(reminder)} className="icon-button" aria-label={`Modifica ${reminder.title}`}>
                      <Icon name="matita" size={15} />
                    </button>
                  )}
                  {reminder.can_delete && (
                    <button type="button" onClick={() => remove(reminder)} className="icon-button text-bad-ink!" aria-label={`Cancella ${reminder.title}`}>
                      <Icon name="cestino" size={15} />
                    </button>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
      {editing && <ReminderDialog people={people} reminder={editing} onClose={() => setEditing(null)} />}
    </div>
  );
}
