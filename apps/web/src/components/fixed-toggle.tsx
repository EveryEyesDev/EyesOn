"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";

import { send } from "@/lib/api";
import type { Position } from "@/lib/types";
import { errorClass, secondaryButtonClass } from "@/lib/ui";
import { useHydrated } from "@/lib/use-hydrated";

type Kind = "fisso" | "temporaneo";
const LABELS: Record<Kind, string> = { fisso: "Fisso", temporaneo: "Temporaneo" };

// The type of a position derived from the invoices, to correct when the import
// gets it wrong (ADR-0025): two buttons, "Fisso" and "Temporaneo". Tapping the
// one not chosen opens the confirmation: an accidental tap moves nothing.
export default function FixedToggle({ position }: { position: Position }) {
  const router = useRouter();
  const hydrated = useHydrated();
  const [asking, setAsking] = useState<Kind | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const current: Kind = position.kind === "fisso" ? "fisso" : "temporaneo";

  async function confirm(target: Kind) {
    if (position.counterparty_id === null) return;
    setBusy(true);
    setError("");
    const result = await send("PUT", "/api/positions/kind", {
      counterparty_id: position.counterparty_id,
      center_id: position.center_id,
      brand: position.brand,
      start: position.start,
      // A manual choice is removed (back to what the invoices say); otherwise
      // the new one is saved.
      kind: position.chosen ? null : target,
    });
    setBusy(false);
    if (!result.ok) return setError(result.message);
    setAsking(null);
    router.refresh();
  }

  if (position.counterparty_id === null) return null;
  return (
    <>
      <div className="inline-flex rounded-full border border-neutral-200 p-0.5" role="group" aria-label="Tipo di postazione">
        {(["fisso", "temporaneo"] as const).map((kind) => (
          <button
            key={kind}
            type="button"
            disabled={!hydrated || busy}
            aria-pressed={current === kind}
            onClick={() => kind !== current && setAsking(kind)}
            className={`rounded-full px-2.5 py-1 text-xs font-semibold transition-colors ${
              current === kind ? "bg-neutral-950 text-white" : "text-neutral-500 hover:text-neutral-900"
            }`}
          >
            {LABELS[kind]}
          </button>
        ))}
      </div>
      {position.chosen && <span className="ml-1.5 text-xs text-neutral-500">(a mano)</span>}
      {asking && (
        <Confirm
          position={position}
          target={asking}
          busy={busy}
          error={error}
          onConfirm={() => confirm(asking)}
          onClose={() => {
            setAsking(null);
            setError("");
          }}
        />
      )}
    </>
  );
}

function Confirm({
  position,
  target,
  busy,
  error,
  onConfirm,
  onClose,
}: {
  position: Position;
  target: Kind;
  busy: boolean;
  error: string;
  onConfirm: () => void;
  onClose: () => void;
}) {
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

  const where = `${position.operator}${position.brand ? ` (${position.brand})` : ""} · ${position.center}`;
  return createPortal(
    <div className="fixed inset-0 z-[80] flex items-center justify-center bg-black/50 p-3 backdrop-blur-[2px] sm:p-4" onClick={onClose}>
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="tipo-titolo"
        onClick={(event) => event.stopPropagation()}
        className="w-full max-w-md space-y-3 rounded-2xl border border-neutral-200/80 bg-white p-5 shadow-xl sm:p-6"
      >
        <p className="section-kicker">Tipo di postazione</p>
        <h2 id="tipo-titolo" className="section-title">
          Segnare come {LABELS[target].toLowerCase()}?
        </h2>
        <p className="text-sm font-semibold text-neutral-800">{where}</p>
        <p className="text-sm text-neutral-600">
          {target === "fisso"
            ? "Esce da Spot e mercatini e va tra le postazioni fisse, anche nelle proiezioni."
            : "Esce dalle postazioni fisse e va tra gli spazi temporanei di Spot e mercatini."}{" "}
          Si può cambiare di nuovo quando si vuole.
        </p>
        {error && <p className={errorClass}>{error}</p>}
        <div className="flex flex-wrap justify-end gap-2 pt-1">
          <button type="button" onClick={onClose} className={secondaryButtonClass}>
            Annulla
          </button>
          <button type="button" disabled={busy} onClick={onConfirm} className="primary-button">
            {busy ? "Attendi…" : `Sì, ${LABELS[target].toLowerCase()}`}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
