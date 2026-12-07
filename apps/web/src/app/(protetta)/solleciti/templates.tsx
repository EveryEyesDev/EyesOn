"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { createPortal } from "react-dom";

import Icon from "@/components/icons";
import { send } from "@/lib/api";
import type { DunningTemplate } from "@/lib/types";
import { errorClass, inputClass, secondaryButtonClass } from "@/lib/ui";

const fieldClass = "flex flex-col gap-1.5 text-xs font-semibold text-neutral-600";

// The placeholders the system replaces in the text (ADR-0011).
const PLACEHOLDERS: [string, string][] = [
  ["{operatore}", "ragione sociale"],
  ["{documento}", "fattura n. 12/A del 01/03/2026"],
  ["{scadenza}", "data di scadenza"],
  ["{giorni}", "giorni di ritardo"],
  ["{residuo}", "quanto resta da pagare"],
  ["{importo}", "totale del documento"],
  ["{centro}", "centro commerciale"],
];

// Dunning templates: created, edited and deleted here.
export default function Templates({ templates }: { templates: DunningTemplate[] }) {
  const [editing, setEditing] = useState<DunningTemplate | "nuovo" | null>(null);
  return (
    <section className="panel p-4 sm:p-5">
      <div className="mb-3 flex items-center justify-between gap-3">
        <div>
          <p className="section-kicker">Modelli</p>
          <h2 className="section-title">Testi dei solleciti</h2>
        </div>
        <button type="button" onClick={() => setEditing("nuovo")} className="secondary-button">
          <Icon name="piu" size={15} />
          Nuovo
        </button>
      </div>
      <ul className="divide-y divide-line">
        {templates.map((template) => (
          <li key={template.id} className="flex items-center gap-3 py-2.5">
            <div className="min-w-0 flex-1">
              <p className="truncate font-semibold">{template.name}</p>
              <p className="truncate text-sm text-neutral-500">{template.subject}</p>
            </div>
            <button type="button" onClick={() => setEditing(template)} className={secondaryButtonClass} aria-label={`Modifica ${template.name}`}>
              <Icon name="matita" size={15} />
            </button>
          </li>
        ))}
      </ul>
      {editing && <TemplateDialog template={editing === "nuovo" ? undefined : editing} onClose={() => setEditing(null)} />}
    </section>
  );
}

function TemplateDialog({ template, onClose }: { template?: DunningTemplate; onClose: () => void }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirm, setConfirm] = useState(false);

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

  async function done(result: { ok: boolean; message?: string }) {
    setBusy(false);
    if (!result.ok) return setError(result.message ?? "Qualcosa è andato storto");
    router.refresh();
    onClose();
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = { name: String(form.get("name")), subject: String(form.get("subject")), body: String(form.get("body")) };
    setBusy(true);
    setError("");
    await done(template ? await send("PUT", `/api/dunning/templates/${template.id}`, body) : await send("POST", "/api/dunning/templates", body));
  }

  async function remove() {
    if (!template) return;
    setBusy(true);
    await done(await send("DELETE", `/api/dunning/templates/${template.id}`));
  }

  return createPortal(
    <div className="fixed inset-0 z-[80] flex items-center justify-center bg-black/50 p-3 backdrop-blur-[2px] sm:p-4" onClick={onClose}>
      <form
        role="dialog"
        aria-modal="true"
        aria-labelledby="modello-titolo"
        onSubmit={submit}
        onClick={(event) => event.stopPropagation()}
        className="max-h-[calc(100dvh-24px)] w-full max-w-xl space-y-3 overflow-y-auto rounded-2xl border border-neutral-200/80 bg-white p-4 shadow-xl sm:max-h-[calc(100dvh-32px)] sm:space-y-4 sm:p-6"
      >
        <div>
          <p className="section-kicker">Solleciti</p>
          <h2 id="modello-titolo" className="section-title">
            {template ? "Modifica il modello" : "Nuovo modello"}
          </h2>
        </div>
        <label className={fieldClass}>
          Nome
          <input name="name" required maxLength={80} defaultValue={template?.name} placeholder="Es. Primo sollecito" className={inputClass} />
        </label>
        <label className={fieldClass}>
          Oggetto
          <input name="subject" required maxLength={200} defaultValue={template?.subject} className={inputClass} />
        </label>
        <label className={fieldClass}>
          Testo
          <textarea name="body" required rows={8} maxLength={10000} defaultValue={template?.body} className={`${inputClass} h-auto py-2 leading-relaxed`} />
        </label>
        <p className="text-[11px] leading-relaxed text-neutral-500">
          Si sostituiscono da soli:{" "}
          {PLACEHOLDERS.map(([code, help], index) => (
            <span key={code}>
              <code className="font-semibold text-neutral-700">{code}</code> {help}
              {index < PLACEHOLDERS.length - 1 ? " · " : "."}
            </span>
          ))}
        </p>
        {error && <p className={errorClass}>{error}</p>}
        <div className="flex flex-wrap items-center justify-end gap-2">
          {template &&
            (confirm ? (
              <button type="button" disabled={busy} onClick={remove} className="secondary-button mr-auto text-bad-ink">
                Conferma: cancella
              </button>
            ) : (
              <button type="button" onClick={() => setConfirm(true)} className="secondary-button mr-auto" aria-label="Cancella il modello">
                <Icon name="cestino" size={15} />
              </button>
            ))}
          <button type="button" onClick={onClose} className={secondaryButtonClass}>
            Annulla
          </button>
          <button type="submit" disabled={busy} className="primary-button">
            {busy ? "Attendi…" : "Salva"}
          </button>
        </div>
      </form>
    </div>,
    document.body,
  );
}
