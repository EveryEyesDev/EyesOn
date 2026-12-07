"use client";

import { useEffect, useState } from "react";
import { createPortal } from "react-dom";

import Icon from "@/components/icons";
import StatusBadge from "@/components/status-badge";
import { formatDate, formatEuro } from "@/lib/format";
import { itemLabel } from "@/lib/open-items";
import type { OpenItem, OpenItems } from "@/lib/types";
import { secondaryButtonClass } from "@/lib/ui";

// Payments to collect and to make (ADR-0009): two small boxes side by side,
// with the total and how many are overdue. The detail opens in a pop-up, in
// pages of 6 items: no scrolling, neither in the page nor in the pop-up.
const PAGE = 6;

type Side = "in" | "out";
const TITLES: Record<Side, string> = { in: "Da incassare", out: "Da pagare" };

export default function OpenItemsTiles({ incoming, outgoing }: { incoming: OpenItems | null; outgoing: OpenItems | null }) {
  const [open, setOpen] = useState<Side | null>(null);
  const data = { in: incoming, out: outgoing };
  return (
    <>
      <section className="mb-5 grid grid-cols-2 gap-3 sm:gap-5" aria-label="Pagamenti da incassare e da fare">
        {(["in", "out"] as const).map((side) => (
          <Tile key={side} side={side} data={data[side]} onOpen={() => setOpen(side)} />
        ))}
      </section>
      {open && <ItemsDialog side={open} data={data[open]} onClose={() => setOpen(null)} />}
    </>
  );
}

const sum = (items: OpenItem[]) => items.reduce((total, item) => total + Number(item.left), 0);

function Tile({ side, data, onOpen }: { side: Side; data: OpenItems | null; onOpen: () => void }) {
  const items = data?.items ?? [];
  const overdue = items.filter((item) => item.overdue_days > 0);
  // On desktop the three oldest, to see right away what it is about.
  const oldest = [...overdue].sort((a, b) => b.overdue_days - a.overdue_days).slice(0, 3);
  return (
    <button type="button" onClick={onOpen} className="panel group flex min-w-0 flex-col p-4 text-left transition-colors hover:border-neutral-400 sm:p-5">
      <span className="flex items-center justify-between gap-2">
        <span className="section-kicker truncate">{TITLES[side]}</span>
        <span className="text-neutral-400 transition-transform group-hover:translate-x-0.5">
          <Icon name="destra" size={15} />
        </span>
      </span>
      <strong className="mt-2 block truncate text-xl tracking-[-.03em] tabular-nums sm:text-2xl">{formatEuro(sum(items))}</strong>
      <span className="mt-1 text-xs text-neutral-500">
        {items.length} {items.length === 1 ? "documento" : "documenti"}
        {overdue.length > 0 && <span className="font-semibold text-neutral-900"> · {overdue.length} scadut{overdue.length === 1 ? "o" : "i"}</span>}
      </span>
      {oldest.length > 0 && (
        <span className="mt-4 hidden space-y-1.5 border-t border-neutral-100 pt-3 sm:block">
          {oldest.map((item) => (
            <span key={item.key} className="flex items-center justify-between gap-3 text-xs">
              <span className="min-w-0 truncate text-neutral-600">{item.counterparty}</span>
              <span className="shrink-0 font-semibold tabular-nums">{formatEuro(item.left)}</span>
            </span>
          ))}
        </span>
      )}
    </button>
  );
}

function ItemsDialog({ side, data, onClose }: { side: Side; data: OpenItems | null; onClose: () => void }) {
  const [onlyOverdue, setOnlyOverdue] = useState(false);
  const [page, setPage] = useState(0);
  const all = data?.items ?? [];
  const shown = onlyOverdue ? all.filter((item) => item.overdue_days > 0) : all;
  const pages = Math.max(1, Math.ceil(shown.length / PAGE));
  const current = Math.min(page, pages - 1);
  const rows = shown.slice(current * PAGE, current * PAGE + PAGE);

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

  const filter = (value: boolean) => {
    setOnlyOverdue(value);
    setPage(0);
  };

  return createPortal(
    <div
      // The pop-up does not scroll (pages of 6): no dragging, so the finger
      // does not move the page behind it, neither up nor sideways (ADR-0023).
      className="fixed inset-0 z-[80] flex touch-none items-center justify-center overscroll-none bg-black/50 p-3 backdrop-blur-[2px] sm:p-4"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="scadenze-titolo"
        onClick={(event) => event.stopPropagation()}
        className="flex max-h-[calc(100dvh-24px)] w-full max-w-xl flex-col gap-3 rounded-2xl border border-neutral-200/80 bg-white p-4 shadow-xl sm:p-6"
      >
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="section-kicker">{side === "in" ? "Fatture e proforma emessi" : "Fatture ricevute"}</p>
            <h2 id="scadenze-titolo" className="section-title">
              {TITLES[side]} · {formatEuro(sum(all))}
            </h2>
          </div>
          <button type="button" onClick={onClose} className="icon-button shrink-0" aria-label="Chiudi">
            <Icon name="chiudi" size={16} />
          </button>
        </div>

        <div className="flex gap-2" role="group" aria-label="Quali documenti">
          {[
            [false, `Tutti (${all.length})`],
            [true, `Scaduti (${all.filter((item) => item.overdue_days > 0).length})`],
          ].map(([value, label]) => (
            <button
              key={String(value)}
              type="button"
              aria-pressed={onlyOverdue === value}
              onClick={() => filter(value as boolean)}
              className={`rounded-full border px-3 py-1.5 text-xs font-semibold ${onlyOverdue === value ? "border-neutral-950 bg-neutral-950 text-white" : "border-neutral-200 text-neutral-600"}`}
            >
              {label as string}
            </button>
          ))}
        </div>

        {rows.length === 0 ? (
          <p className="py-8 text-center text-sm text-neutral-500">{side === "in" ? "Niente da incassare." : "Niente da pagare."}</p>
        ) : (
          <ul className="divide-y divide-neutral-100">
            {rows.map((item) => (
              <li key={item.key} className="flex items-center gap-3 py-2.5">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-semibold" title={item.counterparty}>
                    {item.counterparty}
                  </p>
                  <p className="truncate text-xs text-neutral-500">
                    {itemLabel(item)}
                    {item.centers.length > 0 && ` · ${item.centers.join(", ")}`}
                  </p>
                </div>
                <div className="shrink-0 text-right">
                  <p className="text-sm font-semibold tabular-nums">{formatEuro(item.left)}</p>
                  {item.overdue_days > 0 ? (
                    <StatusBadge tone="dark">da {item.overdue_days} gg</StatusBadge>
                  ) : (
                    <p className="text-[11px] text-neutral-500">scade {item.due_date ? formatDate(item.due_date) : "—"}</p>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}

        <div className="flex items-center justify-between gap-3 border-t border-neutral-100 pt-3">
          <button type="button" disabled={current === 0} onClick={() => setPage(current - 1)} className={secondaryButtonClass} aria-label="Pagina precedente">
            <Icon name="destra" size={14} className="rotate-180" />
          </button>
          <span className="text-xs text-neutral-500">
            Pagina {current + 1} di {pages}
          </span>
          <button type="button" disabled={current >= pages - 1} onClick={() => setPage(current + 1)} className={secondaryButtonClass} aria-label="Pagina successiva">
            <Icon name="destra" size={14} />
          </button>
        </div>
        <p className="text-[11px] leading-snug text-neutral-500">
          {data?.has_movements
            ? `Documenti dal ${formatDate(data.since)}: due mesi prima del primo movimento caricato.`
            : `Nessun estratto conto caricato: documenti dal ${data ? formatDate(data.since) : "—"} che Fatture in Cloud non segna pagati.`}
        </p>
      </div>
    </div>,
    document.body,
  );
}
