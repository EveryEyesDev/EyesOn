"use client";

// Centers as cards, following the "Locali" view of the design prototype
// (ADR-0023). It is a client component only to open and close the edit and add
// forms inside the grid; the numbers arrive ready from the server.

import Link from "next/link";
import { useState } from "react";

import Hint from "@/components/hint";
import Icon from "@/components/icons";
import StatusBadge from "@/components/status-badge";
import { formatEuro } from "@/lib/format";
import type { Center, Counterparty } from "@/lib/types";

import CenterForm from "./center-form";

// A center's numbers in the chosen year.
export type CenterFigures = {
  revenue: number;
  margin: number;
  previous: number | null;
  // The share of all centers' margin that this center brings (0-1).
  share: number;
  positions: number;
};

const whole = new Intl.NumberFormat("it-IT", { maximumFractionDigits: 0 });

export default function CentersGrid({
  centers,
  figures,
  suppliers,
  year,
  offset,
}: {
  centers: Center[];
  figures: Record<number, CenterFigures>;
  suppliers: Counterparty[];
  year: number;
  // The number of the first card on the page (for "01", "02"...).
  offset: number;
}) {
  const [editing, setEditing] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);

  return (
    <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
      {centers.map((center, index) => {
        const f = figures[center.id];
        if (editing === center.id) {
          return (
            <article key={center.id} className="venue-card md:col-span-2 2xl:col-span-3">
              <p className="section-kicker">Modifica</p>
              <h3 className="mb-4">{center.name}</h3>
              <CenterForm center={center} suppliers={suppliers} onDone={() => setEditing(null)} />
            </article>
          );
        }
        const diff = f && f.previous !== null ? f.margin - f.previous : null;
        const pct = f && f.previous ? ((f.margin - f.previous) / Math.abs(f.previous)) * 100 : null;
        const share = Math.max(Math.min((f?.share ?? 0) * 100, 100), 0);
        return (
          <article key={center.id} className={`venue-card group ${center.is_active ? "" : "opacity-60"}`}>
            <div className="flex items-start justify-between">
              <div className="flex min-w-0 items-center gap-3">
                <div className="venue-number">{String(offset + index + 1).padStart(2, "0")}</div>
                <div className="min-w-0">
                  <h3 className="truncate" title={center.name}>
                    {center.name}
                  </h3>
                  <p className="mt-1 truncate text-[10px] text-neutral-400">
                    {center.city ?? "città non indicata"}
                    {center.supplier_name ? ` · ${center.supplier_name}` : ""}
                  </p>
                </div>
              </div>
              <button type="button" onClick={() => setEditing(center.id)} className="icon-button" aria-label={`Modifica ${center.name}`} title="Modifica">
                <Icon name="configurazioni" size={16} />
              </button>
            </div>
            <div className="mt-7 grid grid-cols-2 gap-5">
              <div>
                <span className="card-label block">Margine {year}</span>
                <Hint align="left" text={f ? `Fatturato ${formatEuro(f.revenue)} meno quanto pagato al centro: ${formatEuro(f.margin)}.` : "Nessuna fattura nell'anno."}>
                  <strong className="mt-2 block text-xl tracking-[-.04em] tabular-nums">€ {whole.format(f?.margin ?? 0)}</strong>
                </Hint>
              </div>
              <div>
                <span className="card-label block">Variazione</span>
                {diff === null ? (
                  <strong className="mt-2 block text-xl tracking-[-.04em] text-neutral-400">—</strong>
                ) : (
                  <Hint align="right" text={`Anno prima, stesso periodo: ${formatEuro(f!.previous!)}.`}>
                    <strong className={`mt-2 block text-xl tracking-[-.04em] tabular-nums ${diff < 0 ? "text-neutral-400" : ""}`}>
                      {diff >= 0 ? "+" : "−"}
                      {pct === null ? `€ ${whole.format(Math.abs(diff))}` : `${Math.abs(pct).toFixed(1).replace(".", ",")}%`}
                    </strong>
                  </Hint>
                )}
              </div>
            </div>
            <div className="mt-6 border-t border-neutral-100 pt-5">
              <div className="mb-2 flex justify-between text-[11px]">
                <span className="text-neutral-400">Peso sul margine di tutti i centri</span>
                <strong>{share.toFixed(1).replace(".", ",")}%</strong>
              </div>
              {/* SVG bar: the width is an attribute, allowed by the CSP. */}
              <svg viewBox="0 0 100 6" preserveAspectRatio="none" className="h-1.5 w-full" aria-hidden="true">
                <rect width="100" height="6" rx="3" fill="#f5f5f5" />
                <rect width={share} height="6" rx="3" fill="#3f9d5c" />
              </svg>
            </div>
            <div className="mt-5 flex items-center justify-between gap-2">
              <div className="flex min-w-0 flex-wrap items-center gap-2">
                <StatusBadge tone={center.is_active ? "dark" : "outline"}>{center.is_active ? "Attivo" : "Disattivato"}</StatusBadge>
                <span className="rounded-full bg-neutral-100 px-2 py-1 text-[10px] text-neutral-500">
                  {f?.positions ?? 0} postazioni · {center.contracts} contratti
                </span>
              </div>
              <Link
                href={`/proiezioni?${new URLSearchParams({ anno: String(year), centro: center.name })}`}
                aria-label={`Previsione di ${center.name}`}
                title="Previsione del centro"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-neutral-950 text-white transition-transform group-hover:translate-x-1"
              >
                <Icon name="freccia" size={14} />
              </Link>
            </div>
          </article>
        );
      })}

      {adding ? (
        <article id="nuovo-centro" className="venue-card md:col-span-2 2xl:col-span-3">
          <p className="section-kicker">Anagrafica</p>
          <h3 className="mb-4">Nuovo centro</h3>
          <CenterForm suppliers={suppliers} onDone={() => setAdding(false)} />
        </article>
      ) : (
        <button id="nuovo-centro" type="button" onClick={() => setAdding(true)} className="add-card">
          <span>
            <Icon name="piu" />
          </span>
          <strong>Aggiungi un centro</strong>
          <small>Crea una nuova anagrafica</small>
        </button>
      )}
    </div>
  );
}
