"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import FieldTemplate from "@/components/field-template";
import { send } from "@/lib/api";
import type { ProformaSettings } from "@/lib/types";
import { buttonClass, errorClass, successClass } from "@/lib/ui";
import { useHydrated } from "@/lib/use-hydrated";

// The fields the line description can use: the same placeholders as the
// contracts plus the period (services/core/app/proforma/service.py).
const LINE_FIELDS = ["Operatore", "Postazione", "Centro commerciale", "Periodo"];
// Made-up values for the preview under the field.
const EXAMPLES: Record<string, string> = {
  Operatore: "Gelateria Rossi",
  Postazione: "Isola centrale",
  "Centro commerciale": "Centro Esempio",
  Periodo: "dal 01/12/2026 al 31/12/2026",
};

// The proforma template: the values used for every new proforma. A panel like
// the ones on the other pages (ADR-0023), with the line description built from
// fields inserted with a click.
export default function SettingsForm({ settings }: { settings: ProformaSettings }) {
  const router = useRouter();
  const hydrated = useHydrated();
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const result = await send("PUT", "/api/proforma-settings", {
      vat_rate: form.get("vat_rate"),
      fic_vat_id: Number(form.get("fic_vat_id")),
      payment_days: Number(form.get("payment_days")),
      line_template: form.get("line_template"),
      notes: form.get("notes") ?? "",
    });
    setMessage(result.ok ? { ok: true, text: "Modello salvato." } : { ok: false, text: result.message });
    if (result.ok) router.refresh();
  }

  return (
    <section className="panel p-5 sm:p-6">
      <div className="flex flex-col justify-between gap-1 sm:flex-row sm:items-end">
        <div>
          <p className="section-kicker">Impostazioni</p>
          <h2 className="section-title">Modello del proforma</h2>
        </div>
        <p className="max-w-md text-xs text-neutral-500">
          Valgono per ogni nuovo proforma. L&apos;aspetto del PDF si sceglie su Fatture in Cloud.
        </p>
      </div>
      <form method="post" onSubmit={submit} className="mt-6 grid gap-5 sm:grid-cols-3">
        <label className="form-field">
          IVA %
          <input name="vat_rate" type="number" min="0" max="100" step="0.01" defaultValue={settings.vat_rate} />
        </label>
        <label className="form-field">
          Id aliquota su Fatture in Cloud
          <input name="fic_vat_id" type="number" min="0" defaultValue={settings.fic_vat_id} />
        </label>
        <label className="form-field">
          Giorni per il pagamento
          <input name="payment_days" type="number" min="0" max="365" defaultValue={settings.payment_days} />
        </label>
        <div className="sm:col-span-3">
          <FieldTemplate
            name="line_template"
            label="Descrizione della riga"
            defaultValue={settings.line_template}
            fields={LINE_FIELDS}
            examples={EXAMPLES}
          />
        </div>
        <label className="form-field sm:col-span-3">
          Note in fondo al proforma (es. IBAN per il bonifico)
          <textarea name="notes" rows={3} maxLength={5000} defaultValue={settings.notes} />
        </label>
        <div className="flex flex-wrap items-center justify-end gap-3 border-t border-neutral-100 pt-5 sm:col-span-3">
          {message && <p className={message.ok ? successClass : errorClass}>{message.text}</p>}
          <button type="submit" disabled={!hydrated} className={buttonClass}>
            Salva modello
          </button>
        </div>
      </form>
    </section>
  );
}
