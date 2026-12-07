"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { send } from "@/lib/api";
import {
  KIND_LABELS,
  type Center,
  type Contract,
  type ContractKind,
  type ContractTemplate,
  type Counterparty,
  type Period,
} from "@/lib/types";
import { buttonClass, cardClass, errorClass, inputClass, secondaryButtonClass } from "@/lib/ui";
import { useHydrated } from "@/lib/use-hydrated";

type Props = {
  contract?: Contract;
  centers: Center[];
  clients: Counterparty[];
  templates: ContractTemplate[];
};

const EMPTY_PERIOD: Period = {
  label: "Periodo base",
  weeks: "52",
  pricing: "settimanale",
  purchase_price: "",
  sale_price: "",
  is_christmas: false,
};

// Creates or edits a contract. The backend computes the totals on save
// (app/contracts/calc.py): a single place for the spreadsheet rules.
export default function ContractForm({ contract, centers, clients, templates }: Props) {
  const router = useRouter();
  const hydrated = useHydrated();
  const [periods, setPeriods] = useState<Period[]>(contract?.periods ?? [EMPTY_PERIOD]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function updatePeriod(index: number, changes: Partial<Period>) {
    setPeriods(periods.map((period, i) => (i === index ? { ...period, ...changes } : period)));
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const optionalNumber = (name: string) => (form.get(name) ? Number(form.get(name)) : null);
    setBusy(true);
    setError("");
    const result = await send<Contract>(
      contract ? "PUT" : "POST",
      contract ? `/api/contracts/${contract.id}` : "/api/contracts",
      {
        shopping_center_id: Number(form.get("shopping_center_id")),
        operator_name: form.get("operator_name"),
        operator_email: form.get("operator_email") || null,
        client_id: optionalNumber("client_id"),
        kind: form.get("kind"),
        location: form.get("location") || null,
        start_date: form.get("start_date"),
        end_date: form.get("end_date"),
        template_id: optionalNumber("template_id"),
        notes: form.get("notes") || null,
        // No "id": periods are always saved as new (see the backend).
        periods: periods.map((p) => ({
          label: p.label,
          weeks: p.weeks,
          pricing: p.pricing,
          purchase_price: p.purchase_price,
          sale_price: p.sale_price,
          is_christmas: p.is_christmas,
        })),
      },
    );
    if (result.ok) {
      router.push(`/contratti/${result.data.id}`);
      router.refresh();
      return;
    }
    setError(result.message);
    setBusy(false);
  }

  return (
    <form method="post" onSubmit={submit} className="space-y-6">
      <section className={`${cardClass} grid gap-4 sm:grid-cols-2`}>
        <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
          <span>Centro commerciale</span>
          <select name="shopping_center_id" required defaultValue={contract?.shopping_center_id ?? ""} className={inputClass}>
            <option value="" disabled>
              Scegli…
            </option>
            {centers.map((center) => (
              <option key={center.id} value={center.id}>
                {center.name}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
          <span>Tipo</span>
          <select name="kind" defaultValue={contract?.kind ?? "fisso"} className={inputClass}>
            {(Object.keys(KIND_LABELS) as ContractKind[]).map((kind) => (
              <option key={kind} value={kind}>
                {KIND_LABELS[kind]}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
          <span>Operatore</span>
          <input name="operator_name" required maxLength={255} defaultValue={contract?.operator_name} className={inputClass} />
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
          <span>Email per la firma</span>
          <input name="operator_email" type="email" defaultValue={contract?.operator_email ?? ""} className={inputClass} />
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
          <span>Cliente su Fatture in Cloud</span>
          <select name="client_id" defaultValue={contract?.client_id ?? ""} className={inputClass}>
            <option value="">Non collegato</option>
            {clients.map((client) => (
              <option key={client.id} value={client.id}>
                {client.name}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
          <span>Postazione</span>
          <input name="location" maxLength={255} defaultValue={contract?.location ?? ""} className={inputClass} />
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
          <span>Dal</span>
          <input name="start_date" type="date" required defaultValue={contract?.start_date} className={inputClass} />
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
          <span>Al</span>
          <input name="end_date" type="date" required defaultValue={contract?.end_date} className={inputClass} />
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
          <span>Modello di contratto</span>
          <select name="template_id" defaultValue={contract?.template_id ?? ""} className={inputClass}>
            <option value="">Predefinito</option>
            {templates.map((template) => (
              <option key={template.id} value={template.id}>
                {template.name}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700 sm:col-span-2">
          <span>Note</span>
          <textarea name="notes" rows={2} maxLength={5000} defaultValue={contract?.notes ?? ""} className={inputClass} />
        </label>
      </section>

      <section className={`${cardClass} space-y-4`}>
        <div>
          <h2 className="font-medium">Periodi e prezzi</h2>
          <p className="text-sm text-neutral-500">
            Prezzi IVA esclusa. Acquisto = quanto paga EyesOn al centro; vendita = quanto
            paga l&apos;operatore. &quot;A corpo&quot; = importo per tutto il periodo (es. casette).
          </p>
        </div>
        {periods.map((period, index) => (
          <div key={index} className="grid items-end gap-3 border-t border-neutral-100 pt-4 sm:grid-cols-6">
            <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700 sm:col-span-2">
              <span>Periodo</span>
              <input
                required
                maxLength={80}
                value={period.label}
                onChange={(e) => updatePeriod(index, { label: e.target.value })}
                className={inputClass}
              />
            </label>
            <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
              <span>Settimane</span>
              <input
                required
                type="number"
                min="0.5"
                max="60"
                step="0.5"
                value={period.weeks}
                onChange={(e) => updatePeriod(index, { weeks: e.target.value })}
                className={inputClass}
              />
            </label>
            <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
              <span>Prezzo</span>
              <select
                value={period.pricing}
                onChange={(e) => updatePeriod(index, { pricing: e.target.value as Period["pricing"] })}
                className={inputClass}
              >
                <option value="settimanale">A settimana</option>
                <option value="a_corpo">A corpo</option>
              </select>
            </label>
            <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
              <span>Acquisto €</span>
              <input
                required
                type="number"
                min="0"
                step="0.01"
                value={period.purchase_price}
                onChange={(e) => updatePeriod(index, { purchase_price: e.target.value })}
                className={inputClass}
              />
            </label>
            <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
              <span>Vendita €</span>
              <input
                required
                type="number"
                min="0"
                step="0.01"
                value={period.sale_price}
                onChange={(e) => updatePeriod(index, { sale_price: e.target.value })}
                className={inputClass}
              />
            </label>
            <label className="flex items-center gap-2 text-sm sm:col-span-2">
              <input
                type="checkbox"
                checked={period.is_christmas}
                onChange={(e) => updatePeriod(index, { is_christmas: e.target.checked })}
              />
              Periodo natalizio
            </label>
            {periods.length > 1 && (
              <button
                type="button"
                onClick={() => setPeriods(periods.filter((_, i) => i !== index))}
                className={`${secondaryButtonClass} sm:col-start-6`}
              >
                Rimuovi
              </button>
            )}
          </div>
        ))}
        <button
          type="button"
          onClick={() => setPeriods([...periods, { ...EMPTY_PERIOD, label: "Natale", weeks: "4", is_christmas: true }])}
          className={secondaryButtonClass}
        >
          + Aggiungi periodo
        </button>
      </section>

      {error && <p className={errorClass}>{error}</p>}
      <button type="submit" disabled={busy || !hydrated} className={buttonClass}>
        {contract ? "Salva modifiche" : "Crea contratto"}
      </button>
    </form>
  );
}
