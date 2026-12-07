import type { Compare } from "@/lib/types";

import { periodLabel } from "@/lib/period";

// What you are looking at and what it is compared with, said plainly at the top
// of the page: the dashboard has to explain itself. Look from the design
// prototype (ADR-0023): a panel with two columns, a small overline and text.
// The arrows on the whole page refer to the second period.

const HOW: Record<Compare, string> = {
  anno: "lo stesso periodo, un anno prima",
  precedente: "il periodo subito prima, con gli stessi giorni",
  nessuno: "",
};

function days(start: string, end: string): number {
  return Math.round((Date.parse(`${end}T12:00:00Z`) - Date.parse(`${start}T12:00:00Z`)) / 86_400_000) + 1;
}

export default function CompareBanner({
  start,
  end,
  compare,
  compareStart,
  compareEnd,
  what = "le fatture di Fatture in Cloud",
}: {
  start: string;
  end: string;
  compare: Compare;
  compareStart: string | null;
  compareEnd: string | null;
  what?: string;
}) {
  return (
    <section aria-label="Periodo e confronto" className="panel mb-5 grid gap-4 p-5 sm:grid-cols-2">
      <div>
        <p className="section-kicker">Stai guardando</p>
        <p className="section-title tabular-nums">{periodLabel(start, end)}</p>
        <p className="mt-1 text-xs text-neutral-500">
          {days(start, end)} giorni · {what} con data in questo periodo
        </p>
      </div>
      <div className="border-t border-neutral-100 pt-4 sm:border-t-0 sm:border-l sm:pt-0 sm:pl-5">
        <p className="section-kicker">Lo confronti con</p>
        {compareStart && compareEnd && compare !== "nessuno" ? (
          <>
            <p className="section-title tabular-nums">{periodLabel(compareStart, compareEnd)}</p>
            <p className="mt-1 text-xs text-neutral-500">{HOW[compare]}: le variazioni ▲ ▼ della pagina si riferiscono a questo periodo.</p>
          </>
        ) : (
          <>
            <p className="section-title">Nessun confronto</p>
            <p className="mt-1 text-xs text-neutral-500">Si vedono solo i numeri del periodo, senza variazioni.</p>
          </>
        )}
      </div>
    </section>
  );
}
