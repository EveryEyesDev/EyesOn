"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";

import ClientPicker from "@/components/client-picker";
import Icon from "@/components/icons";
import { send } from "@/lib/api";
import { formatDate, formatEuro } from "@/lib/format";
import type { Counterparty, Proforma, ProformaPreview } from "@/lib/types";
import { buttonClass, errorClass, secondaryButtonClass } from "@/lib/ui";

type Props = { proforma: Proforma; onClose: () => void };

// The proforma preview before issuing it (ADR-0006): addressee, line, amounts,
// due date and notes as they go to Fatture in Cloud. FIC assigns the number.
// From here the client is linked if missing and the sending is confirmed: it is
// the app's only write to FIC, and it only writes proformas.
export default function ProformaPreviewDialog({ proforma, onClose }: Props) {
  const router = useRouter();
  const [preview, setPreview] = useState<ProformaPreview | null>(null);
  const [clients, setClients] = useState<Counterparty[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const result = await send<ProformaPreview>("GET", `/api/proforma/${proforma.id}/preview`);
    if (result.ok) setPreview(result.data);
    else setError(result.message);
  }, [proforma.id]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the request starts on open, the state arrives after the response
    load();
  }, [load]);

  // Clients are only needed if the proforma has no addressee yet.
  const needsClient = preview !== null && !preview.demo && preview.customer === null;
  useEffect(() => {
    if (!needsClient || clients !== null) return;
    send<Counterparty[]>("GET", "/api/counterparties?supplier=false").then((result) =>
      setClients(result.ok ? result.data : []),
    );
  }, [needsClient, clients]);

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

  async function emit() {
    setBusy(true);
    setError("");
    const result = await send("POST", `/api/proforma/${proforma.id}/emit`);
    setBusy(false);
    if (!result.ok) {
      setError(result.message);
      return;
    }
    router.refresh();
    onClose();
  }

  const p = preview?.proforma ?? proforma;
  const ready = preview !== null && preview.problems.length === 0;

  return createPortal(
    <div className="fixed inset-0 z-[80] flex items-end justify-center bg-black/40 sm:items-center sm:p-6" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="anteprima-titolo"
        onClick={(event) => event.stopPropagation()}
        className="flex max-h-[92dvh] w-full max-w-xl flex-col overflow-hidden rounded-t-2xl bg-white shadow-xl sm:rounded-2xl"
      >
        <div className="flex items-start justify-between gap-3 border-b border-neutral-100 px-5 py-4">
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-neutral-500">
              Anteprima · proforma, non fattura
            </p>
            <h2 id="anteprima-titolo" className="mt-1 text-lg font-semibold text-neutral-950">
              {p.operator_name}
            </h2>
            <p className="text-xs text-neutral-500">{p.shopping_center}</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Chiudi l'anteprima" className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100">
            <Icon name="chiudi" size={18} />
          </button>
        </div>

        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto px-5 py-5 text-sm">
          {preview?.demo && (
            <p className="rounded-lg bg-neutral-100 px-3 py-2 text-xs text-neutral-700">
              Contratto demo: emettendo, il proforma prende un numero DEMO e <strong>non va su Fatture in Cloud</strong>. Si
              toglie con il resto della demo.
            </p>
          )}

          <section className="grid gap-4 sm:grid-cols-2">
            <div className="min-w-0">
              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-neutral-500">Intestato a</p>
              {preview?.customer ? (
                <div className="mt-1">
                  <p className="font-semibold text-neutral-950">{preview.customer.name}</p>
                  {preview.customer.vat_number && <p className="text-xs text-neutral-600">P.IVA {preview.customer.vat_number}</p>}
                  {preview.customer.tax_code && preview.customer.tax_code !== preview.customer.vat_number && (
                    <p className="text-xs text-neutral-600">C.F. {preview.customer.tax_code}</p>
                  )}
                  <p className="mt-1 text-[11px] text-neutral-500">Indirizzo e PEC/SDI dalla sua scheda su Fatture in Cloud</p>
                </div>
              ) : preview?.demo ? (
                <p className="mt-1 text-neutral-700">{p.operator_name} (demo)</p>
              ) : (
                <p className="mt-1 font-semibold text-bad-ink">Nessun cliente collegato</p>
              )}
            </div>
            <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
              <div>
                <dt className="text-neutral-500">Data</dt>
                <dd className="font-semibold text-neutral-950">{formatDate(p.issue_date)}</dd>
              </div>
              <div>
                <dt className="text-neutral-500">Scadenza</dt>
                <dd className="font-semibold text-neutral-950">{formatDate(p.due_date)}</dd>
              </div>
              <div className="col-span-2">
                <dt className="text-neutral-500">Numero</dt>
                <dd className="text-neutral-700">{p.fic_number ?? "Lo assegna Fatture in Cloud"}</dd>
              </div>
            </dl>
          </section>

          {needsClient && preview?.proforma.status === "bozza" && (
            <section className="space-y-2 rounded-xl border border-neutral-200 p-3">
              <p className="text-xs font-semibold text-neutral-800">Collega il cliente di Fatture in Cloud</p>
              {clients === null ? (
                <p className="text-xs text-neutral-500">Carico i clienti…</p>
              ) : (
                <ClientPicker contractId={p.contract_id} clients={clients} currentId={null} onLinked={load} />
              )}
            </section>
          )}

          <section>
            <p className="mb-2 text-[11px] font-semibold uppercase tracking-[0.12em] text-neutral-500">Descrizione</p>
            <p className="whitespace-pre-wrap break-words rounded-lg bg-neutral-50 px-3 py-2.5 text-neutral-900">{p.description}</p>
          </section>

          <section className="space-y-1.5 border-t border-neutral-100 pt-4 tabular-nums">
            <div className="flex justify-between gap-4">
              <span className="text-neutral-600">Imponibile</span>
              <span>{formatEuro(p.amount_net)}</span>
            </div>
            <div className="flex justify-between gap-4">
              <span className="text-neutral-600">IVA {Number(p.vat_rate)}%</span>
              <span>{formatEuro(preview?.amount_vat ?? Number(p.amount_gross) - Number(p.amount_net))}</span>
            </div>
            <div className="flex justify-between gap-4 border-t border-neutral-100 pt-2 text-base font-semibold text-neutral-950">
              <span>Totale da pagare</span>
              <span>{formatEuro(p.amount_gross)}</span>
            </div>
          </section>

          {preview?.notes && (
            <section>
              <p className="mb-2 text-[11px] font-semibold uppercase tracking-[0.12em] text-neutral-500">Note</p>
              <p className="whitespace-pre-wrap break-words text-xs text-neutral-700">{preview.notes}</p>
            </section>
          )}

          {preview && preview.problems.length > 0 && (
            <ul className="space-y-1 rounded-lg bg-red-50 px-3 py-2.5 text-xs text-bad-ink">
              {preview.problems.map((problem) => (
                <li key={problem}>{problem}</li>
              ))}
            </ul>
          )}
          {error && <p className={errorClass}>{error}</p>}
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-neutral-100 px-5 py-4">
          <button type="button" onClick={onClose} className={secondaryButtonClass}>
            Chiudi
          </button>
          {proforma.status === "bozza" && (
            <button type="button" disabled={!ready || busy} onClick={emit} className={buttonClass}>
              {busy ? "Invio…" : preview?.demo ? "Emetti (demo)" : "Emetti su Fatture in Cloud"}
            </button>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
