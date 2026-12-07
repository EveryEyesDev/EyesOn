"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { send } from "@/lib/api";
import type { Proforma, ProformaStatus } from "@/lib/types";
import { errorClass, secondaryButtonClass } from "@/lib/ui";

import ProformaPreviewDialog from "./proforma-preview";

// The actions allowed for each proforma state (same rules as the backend,
// app/proforma/service.py, which checks them again anyway). compact: the small
// buttons on the pipeline cards.
export default function ProformaActions({ proforma, compact = false }: { proforma: Proforma; compact?: boolean }) {
  const router = useRouter();
  const buttonClass = compact
    ? "rounded-lg border border-neutral-200 bg-white px-2.5 py-1.5 text-[11px] font-semibold text-neutral-700 hover:border-neutral-950 hover:text-neutral-950 disabled:opacity-40"
    : secondaryButtonClass;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [previewing, setPreviewing] = useState(false);

  async function run(path: string, body?: unknown) {
    setBusy(true);
    setError("");
    const result = await send("POST", path, body);
    if (result.ok) router.refresh();
    else setError(result.message);
    setBusy(false);
  }

  function status(next: ProformaStatus, question: string) {
    if (window.confirm(question)) run(`/api/proforma/${proforma.id}/status`, { status: next });
  }

  return (
    <div className="flex flex-wrap gap-2">
      {proforma.status === "bozza" && (
        <>
          {/* The only write to Fatture in Cloud: it is issued from the preview (ADR-0006). */}
          <button type="button" disabled={busy} onClick={() => setPreviewing(true)} className={buttonClass}>
            Anteprima ed emetti
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => status("annullato", "Annullare la bozza?")}
            className={buttonClass}
          >
            Annulla
          </button>
        </>
      )}
      {proforma.status === "emesso" && (
        <>
          <button
            type="button"
            disabled={busy}
            onClick={() => status("pagato", "Segnare il proforma come pagato oggi?")}
            className={buttonClass}
          >
            Segna pagato
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              status("annullato", "Annullare il proforma? Ricordati di annullarlo anche su Fatture in Cloud.")
            }
            className={buttonClass}
          >
            Annulla
          </button>
        </>
      )}
      {(proforma.status === "emesso" || proforma.status === "pagato") && (
        <button
          type="button"
          disabled={busy}
          onClick={() =>
            status(
              "fatturato",
              "La fattura è stata emessa da Fatture in Cloud? Il gestionale non crea fatture: segna solo lo stato.",
            )
          }
          className={buttonClass}
        >
          Segna fatturato
        </button>
      )}
      {error && <p className={errorClass}>{error}</p>}
      {previewing && <ProformaPreviewDialog proforma={proforma} onClose={() => setPreviewing(false)} />}
    </div>
  );
}
