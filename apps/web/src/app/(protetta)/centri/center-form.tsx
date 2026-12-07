"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { send } from "@/lib/api";
import type { Center, Counterparty } from "@/lib/types";
import { buttonClass, errorClass, inputClass, secondaryButtonClass } from "@/lib/ui";
import { useHydrated } from "@/lib/use-hydrated";

type Props = {
  center?: Center;
  suppliers: Counterparty[];
  onDone?: () => void;
};

// The same form to create a center and to edit it.
export default function CenterForm({ center, suppliers, onDone }: Props) {
  const router = useRouter();
  const hydrated = useHydrated();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    const supplier = form.get("supplier_id");
    setBusy(true);
    setError("");
    const result = await send(center ? "PUT" : "POST", center ? `/api/centers/${center.id}` : "/api/centers", {
      name: form.get("name"),
      city: form.get("city") || null,
      keywords: form.get("keywords") ?? "",
      supplier_id: supplier ? Number(supplier) : null,
      is_active: center ? form.get("is_active") === "on" : true,
    });
    setBusy(false);
    if (!result.ok) {
      setError(result.message);
      return;
    }
    if (!center) formElement.reset();
    router.refresh();
    onDone?.();
  }

  return (
    <form method="post" onSubmit={submit} className="grid gap-3 sm:grid-cols-2">
      <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
        <span>Nome</span>
        <input name="name" required maxLength={120} defaultValue={center?.name} className={inputClass} />
      </label>
      <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
        <span>Città</span>
        <input name="city" maxLength={120} defaultValue={center?.city ?? ""} className={inputClass} />
      </label>
      <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700 sm:col-span-2">
        <span>Parole chiave nelle fatture, separate da | (es. ametista|bologna)</span>
        <input name="keywords" maxLength={2000} defaultValue={center?.keywords} className={inputClass} />
      </label>
      <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
        <span>Fornitore che fattura il centro (da Fatture in Cloud)</span>
        <select name="supplier_id" defaultValue={center?.supplier_id ?? ""} className={inputClass}>
          <option value="">Nessuno</option>
          {suppliers.map((supplier) => (
            <option key={supplier.id} value={supplier.id}>
              {supplier.name}
            </option>
          ))}
        </select>
      </label>
      {center && (
        <label className="flex items-center gap-2 self-end text-sm">
          <input name="is_active" type="checkbox" defaultChecked={center.is_active} />
          Attivo
        </label>
      )}
      {error && <p className={`${errorClass} sm:col-span-2`}>{error}</p>}
      <div className="flex gap-2 sm:col-span-2">
        <button type="submit" disabled={busy || !hydrated} className={buttonClass}>
          {center ? "Salva" : "Aggiungi centro"}
        </button>
        {onDone && (
          <button type="button" onClick={onDone} className={secondaryButtonClass}>
            Annulla
          </button>
        )}
      </div>
    </form>
  );
}
