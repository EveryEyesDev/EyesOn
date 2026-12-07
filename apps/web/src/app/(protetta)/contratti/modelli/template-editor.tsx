"use client";

import { useRouter } from "next/navigation";
import { useRef, useState, type FormEvent } from "react";

import { send } from "@/lib/api";
import type { ContractTemplate, Placeholder } from "@/lib/types";
import { buttonClass, cardClass, errorClass, inputClass, successClass } from "@/lib/ui";
import { useHydrated } from "@/lib/use-hydrated";

// Edits an existing template or creates a new one (template absent). The
// buttons under the text insert a placeholder, like [Operatore], where the
// cursor is (ADR-0024).
export default function TemplateEditor({ template, placeholders }: { template?: ContractTemplate; placeholders: Placeholder[] }) {
  const router = useRouter();
  const textRef = useRef<HTMLTextAreaElement>(null);

  function insert(label: string) {
    const area = textRef.current;
    if (!area) return;
    const text = `[${label}]`;
    const start = area.selectionStart;
    area.setRangeText(text, start, area.selectionEnd, "end");
    area.focus();
  }

  const hydrated = useHydrated();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setBusy(true);
    setMessage(null);
    const result = await send(
      template ? "PUT" : "POST",
      template ? `/api/contract-templates/${template.id}` : "/api/contract-templates",
      { name: form.get("name"), body: form.get("body") },
    );
    setBusy(false);
    if (!result.ok) {
      setMessage({ ok: false, text: result.message });
      return;
    }
    setMessage({ ok: true, text: "Modello salvato." });
    if (!template) formElement.reset();
    router.refresh();
  }

  return (
    <form method="post" onSubmit={submit} className={`${cardClass} space-y-3`}>
      <label className="block flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
        <span>Nome del modello</span>
        <input name="name" required maxLength={120} defaultValue={template?.name} className={inputClass} />
      </label>
      <label className="block flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
        <span>Testo</span>
        <textarea
          name="body"
          required
          rows={template ? 18 : 8}
          maxLength={50000}
          defaultValue={template?.body}
          ref={textRef}
          // inputClass has the fixed height of single-line fields (h-10): here
          // the whole contract text must be visible, so free height and at
          // least 22 visible rows (it can be stretched by dragging).
          className={`${inputClass} h-auto! min-h-[28rem] resize-y py-3 text-sm! leading-6`}
        />
      </label>
      <div className="flex flex-wrap gap-1.5" aria-label="Inserisci un segnaposto">
        {placeholders.map((placeholder) => (
          <button
            key={placeholder.key}
            type="button"
            onClick={() => insert(placeholder.label)}
            title={placeholder.description}
            className="field-button"
          >
            + {placeholder.label}
          </button>
        ))}
      </div>
      {message && <p className={message.ok ? successClass : errorClass}>{message.text}</p>}
      <button type="submit" disabled={busy || !hydrated} className={buttonClass}>
        {template ? "Salva modello" : "Crea modello"}
      </button>
    </form>
  );
}
