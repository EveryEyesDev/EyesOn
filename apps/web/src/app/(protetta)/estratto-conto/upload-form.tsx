"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { send } from "@/lib/api";
import { buttonClass, cardClass, errorClass, inputClass, successClass } from "@/lib/ui";
import { useHydrated } from "@/lib/use-hydrated";

const MAX_BYTES = 5 * 1024 * 1024;

// Reads the file in the browser and sends it to the backend in base64: the
// backend recognises encoding, separator and columns on its own
// (app/bank/parser.py).
function readAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1] ?? "");
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

export default function UploadForm() {
  const router = useRouter();
  const hydrated = useHydrated();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const file = new FormData(formElement).get("file");
    if (!(file instanceof File) || file.size === 0) return;
    if (file.size > MAX_BYTES) {
      setMessage({ ok: false, text: "Il file supera i 5 MB" });
      return;
    }
    setBusy(true);
    setMessage(null);
    const result = await send<{ new_rows: number; duplicate_rows: number; matched: number }>(
      "POST",
      "/api/bank/imports",
      { filename: file.name, content_base64: await readAsBase64(file) },
    );
    setBusy(false);
    if (!result.ok) {
      setMessage({ ok: false, text: result.message });
      return;
    }
    const { new_rows, duplicate_rows, matched } = result.data;
    setMessage({
      ok: true,
      text: `${new_rows} movimenti nuovi, ${duplicate_rows} già presenti, ${matched} incassi abbinati da soli ai proforma.`,
    });
    formElement.reset();
    router.refresh();
  }

  return (
    <form id="carica" method="post" onSubmit={submit} className={`${cardClass} space-y-3`}>
      <div>
        <p className="section-kicker">Importazione</p>
        <h2 className="section-title">Carica l&apos;estratto conto</h2>
      </div>
      <p className="text-xs text-neutral-500">
        Il file CSV esportato dall&apos;home banking. Si può caricare più volte: i movimenti già presenti
        non vengono duplicati.
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <input name="file" type="file" accept=".csv,text/csv,text/plain" required className={`${inputClass} w-auto py-2`} />
        <button type="submit" disabled={busy || !hydrated} className={buttonClass}>
          {busy ? "Caricamento…" : "Importa"}
        </button>
      </div>
      {message && <p className={message.ok ? successClass : errorClass}>{message.text}</p>}
    </form>
  );
}
