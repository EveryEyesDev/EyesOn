"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { send } from "@/lib/api";
import type { Sector } from "@/lib/types";
import { buttonClass, errorClass, inputClass, secondaryButtonClass } from "@/lib/ui";
import { useHydrated } from "@/lib/use-hydrated";

// Creates or edits a sector with its keywords (usually the brands). On save the
// system re-reads every invoice line.
export default function SectorForm({ sector }: { sector?: Sector }) {
  const router = useRouter();
  const hydrated = useHydrated();
  const [editing, setEditing] = useState(!sector);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setBusy(true);
    setError("");
    const result = await send(sector ? "PUT" : "POST", sector ? `/api/sectors/${sector.id}` : "/api/sectors", {
      name: form.get("name"),
      keywords: form.get("keywords") ?? "",
    });
    setBusy(false);
    if (!result.ok) {
      setError(result.message);
      return;
    }
    if (sector) setEditing(false);
    else formElement.reset();
    router.refresh();
  }

  async function remove() {
    if (!sector || !window.confirm(`Eliminare la merceologia «${sector.name}»?`)) return;
    setBusy(true);
    const result = await send("DELETE", `/api/sectors/${sector.id}`);
    setBusy(false);
    if (result.ok) router.refresh();
    else setError(result.message);
  }

  if (sector && !editing) {
    return (
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-medium">{sector.name}</p>
          <p className="mt-1 break-words text-sm text-neutral-500">
            {sector.keywords ? sector.keywords.split("|").join(" · ") : "Nessuna parola chiave"}
          </p>
        </div>
        <div className="flex gap-2">
          <button type="button" onClick={() => setEditing(true)} className={secondaryButtonClass}>
            Modifica
          </button>
          <button type="button" onClick={remove} disabled={busy} className={secondaryButtonClass}>
            Elimina
          </button>
        </div>
        {error && <p className={errorClass}>{error}</p>}
      </div>
    );
  }

  return (
    <form method="post" onSubmit={submit} className="grid gap-3 sm:grid-cols-[14rem_1fr_auto] sm:items-end">
      <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
        <span>Nome</span>
        <input name="name" required maxLength={80} defaultValue={sector?.name} className={inputClass} />
      </label>
      <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
        <span>Insegne e prodotti nelle fatture, separati da | (es. velluto|lumio)</span>
        <input name="keywords" maxLength={2000} defaultValue={sector?.keywords} className={inputClass} />
      </label>
      <div className="flex gap-2">
        <button type="submit" disabled={busy || !hydrated} className={buttonClass}>
          {sector ? "Salva" : "Aggiungi"}
        </button>
        {sector && (
          <button type="button" onClick={() => setEditing(false)} className={secondaryButtonClass}>
            Annulla
          </button>
        )}
      </div>
      {error && <p className={`${errorClass} sm:col-span-3`}>{error}</p>}
    </form>
  );
}
