"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { createPortal } from "react-dom";

import { send } from "@/lib/api";
import { formatEuro } from "@/lib/format";
import type { DunningTemplate, OverdueItem } from "@/lib/types";
import { errorClass, inputClass, secondaryButtonClass } from "@/lib/ui";

const fieldClass = "flex flex-col gap-1.5 text-xs font-semibold text-neutral-600";

type Draft = { to: string | null; subject: string; body: string };

// The reminder dialog (ADR-0011): you pick the template, the system fills in
// recipient, subject and text, you check it (everything can be changed) and
// send. The email is remembered for the operator.
export default function SendDialog({
  item,
  templates,
  configured,
  onClose,
}: {
  item: OverdueItem;
  templates: DunningTemplate[];
  // Without Resend configured it can be prepared and read, but not sent.
  configured: boolean;
  onClose: () => void;
}) {
  const router = useRouter();
  // The second template if a reminder has already gone out, otherwise the
  // first.
  const [templateId, setTemplateId] = useState(templates[Math.min(item.sent_count, templates.length - 1)]?.id ?? 0);
  const [to, setTo] = useState(item.email ?? "");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  // For each template picked, the ready text from the backend (placeholders
  // already replaced). If another one is picked in the meantime, the old answer
  // is ignored.
  useEffect(() => {
    if (!templateId) return;
    let current = true;
    send<Draft>("POST", "/api/dunning/preview", { item: item.key, template_id: templateId }).then((result) => {
      if (!current) return;
      if (!result.ok) return setError(result.message);
      setSubject(result.data.subject);
      setBody(result.data.body);
      setTo((typed) => typed || result.data.to || "");
    });
    return () => {
      current = false;
    };
  }, [item.key, templateId]);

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
    const remember = new FormData(event.currentTarget).get("remember") === "on";
    setBusy(true);
    setError("");
    const result = await send("POST", "/api/dunning/send", { item: item.key, to: to.trim(), subject, body, template_id: templateId || null, remember });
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
        aria-labelledby="sollecito-titolo"
        onSubmit={submit}
        onClick={(event) => event.stopPropagation()}
        className="max-h-[calc(100dvh-24px)] w-full max-w-xl space-y-3 overflow-y-auto rounded-2xl border border-neutral-200/80 bg-white p-4 shadow-xl sm:max-h-[calc(100dvh-32px)] sm:space-y-4 sm:p-6"
      >
        <div>
          <p className="section-kicker">Sollecito · resta {formatEuro(item.left)}</p>
          <h2 id="sollecito-titolo" className="section-title truncate">
            {item.counterparty}
          </h2>
        </div>

        {/* On the phone one below the other: side by side, the template name
            and the email were cut in half. */}
        <div className="grid gap-3 sm:grid-cols-2 sm:gap-4">
          <label className={fieldClass}>
            Modello
            <select value={templateId} onChange={(event) => setTemplateId(Number(event.target.value))} className={inputClass}>
              {templates.map((template) => (
                <option key={template.id} value={template.id}>
                  {template.name}
                </option>
              ))}
            </select>
          </label>
          <label className={fieldClass}>
            A (email)
            <input type="email" required maxLength={254} value={to} onChange={(event) => setTo(event.target.value)} placeholder="email dell'operatore" className={inputClass} />
          </label>
        </div>

        <label className={fieldClass}>
          Oggetto
          <input required maxLength={200} value={subject} onChange={(event) => setSubject(event.target.value)} className={inputClass} />
        </label>

        <label className={fieldClass}>
          Testo
          <textarea required rows={8} maxLength={10000} value={body} onChange={(event) => setBody(event.target.value)} className={`${inputClass} h-auto py-2 leading-relaxed`} />
        </label>

        <label className="flex items-center gap-2 text-xs text-neutral-600">
          <input name="remember" type="checkbox" defaultChecked />
          Usa questa email per i prossimi solleciti a questo operatore
        </label>

        {!configured && <p className="text-xs text-neutral-500">Invio email non ancora attivo sul server: il testo si può preparare ma non mandare.</p>}
        {error && <p className={errorClass}>{error}</p>}
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" onClick={onClose} className={secondaryButtonClass}>
            Annulla
          </button>
          <button type="submit" disabled={busy || !configured || !subject || !body} className="primary-button">
            {busy ? "Invio…" : "Manda il sollecito"}
          </button>
        </div>
      </form>
    </div>,
    document.body,
  );
}
