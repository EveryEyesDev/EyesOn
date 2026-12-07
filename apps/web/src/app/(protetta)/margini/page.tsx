import { redirect } from "next/navigation";

import { ChartCard, change, compactEuro, Delta, Donut, Metric } from "@/components/charts";
import CompareBanner from "@/components/compare-banner";
import { FilterPills, FilterTabs, SearchForm } from "@/components/filter-bar";
import Hint from "@/components/hint";
import MissingYears from "@/components/missing-years";
import PageHeader from "@/components/page-header";
import ListPanel from "@/components/list-panel";
import Pager, { pageOf } from "@/components/pager";
import PeriodFilter from "@/components/period-filter";
import { formatEuro } from "@/lib/format";
import { homeFor } from "@/lib/navigation";
import { type PeriodParams, periodLabel, periodParams, periodQuery, resolvePeriod } from "@/lib/period";
import { backendGet, requireUser } from "@/lib/session";
import type { DashboardData } from "@/lib/types";

type Params = PeriodParams & { vista?: string; ordina?: string; cerca?: string; pagina?: string };

const VIEWS = {
  centri: {
    label: "Centri",
    one: "centro",
    cost: "Pagato al centro",
    costHint: "Quanto è stato pagato al centro nel periodo (fatture ricevute attribuite al centro).",
  },
  merceologie: {
    label: "Merceologie",
    one: "merceologia",
    cost: "Quota dei costi",
    costHint: "La parte dei costi dei centri che tocca alla merceologia, in proporzione ai suoi ricavi in ogni centro.",
  },
  operatori: {
    label: "Operatori",
    one: "operatore",
    cost: "Quota dei costi",
    costHint: "La parte dei costi dei centri che tocca all'operatore, in proporzione ai ricavi che porta in ogni centro.",
  },
} as const;
type View = keyof typeof VIEWS;

const SORTS = {
  margine: "Margine più alto",
  variazione: "Chi migliora di più",
  peggio: "Chi peggiora di più",
  percentuale: "Margine % più alto",
  fatturato: "Fatturato più alto",
  nome: "Nome (A-Z)",
} as const;
type Sort = keyof typeof SORTS;

type Row = { name: string; revenue: number; cost: number; margin: number; previous: number | null };

// The Margin section: the full list of centers, sectors and operators that the
// dashboard only shows in part. Same period and same comparison as the
// dashboard.
export default async function MarginsPage({ searchParams }: { searchParams: Promise<Params> }) {
  const user = await requireUser({ roles: ["admin", "amministrazione"] });
  if (homeFor(user.role) !== "/") redirect(homeFor(user.role));

  const params = await searchParams;
  const period = resolvePeriod(params);
  const view: View = params.vista && params.vista in VIEWS ? (params.vista as View) : "centri";
  const sort: Sort = params.ordina && params.ordina in SORTS ? (params.ordina as Sort) : "margine";
  const search = (params.cerca ?? "").trim().toLowerCase();
  const data = await backendGet<DashboardData>(`/api/dashboard?${periodQuery(period)}`);
  const shown = data ? { start: data.start, end: data.end } : { start: period.start, end: period.end };
  const compareLabel =
    data?.compare_start && data.compare_end
      ? `${period.compare === "anno" ? "anno prima" : "periodo prima"} (${periodLabel(data.compare_start, data.compare_end)})`
      : "";
  const n = (value: string | null) => (value === null ? null : Number(value));

  const all: Row[] = !data
    ? []
    : view === "centri"
      ? data.centers.map((c) => ({ name: c.name, revenue: Number(c.revenue), cost: Number(c.cost), margin: Number(c.margin), previous: n(c.previous_margin) }))
      : (view === "merceologie" ? data.sectors : data.operators).map((r) => ({
          name: r.name,
          revenue: Number(r.revenue),
          cost: Number(r.cost_share),
          margin: Number(r.margin),
          previous: n(r.previous_margin),
        }));
  const pct = (r: Row) => (r.revenue ? (r.margin / r.revenue) * 100 : 0);
  const diff = (r: Row) => (r.previous === null ? 0 : r.margin - r.previous);
  const sorters: Record<Sort, (a: Row, b: Row) => number> = {
    margine: (a, b) => b.margin - a.margin,
    variazione: (a, b) => diff(b) - diff(a),
    peggio: (a, b) => diff(a) - diff(b),
    percentuale: (a, b) => pct(b) - pct(a),
    fatturato: (a, b) => b.revenue - a.revenue,
    nome: (a, b) => a.name.localeCompare(b.name, "it"),
  };
  const rows = all.filter((r) => !search || r.name.toLowerCase().includes(search)).sort(sorters[sort]);
  const paged = pageOf(rows, params.pagina, 12);
  const totalMargin = all.reduce((sum, r) => sum + r.margin, 0);
  const totalRevenue = all.reduce((sum, r) => sum + r.revenue, 0);
  const totalPrevious = all.some((r) => r.previous !== null) ? all.reduce((sum, r) => sum + (r.previous ?? 0), 0) : null;
  const losing = all.filter((r) => r.margin < 0);
  const base = { ...periodParams(period), vista: view };
  const href = (extra: Record<string, string>) => `/margini?${new URLSearchParams({ ...base, ...extra }).toString()}`;
  const v = VIEWS[view];

  const totalCost = all.reduce((sum, r) => sum + r.cost, 0);
  const vsTotal = change(totalMargin, totalPrevious);
  const topPct = [...all].filter((r) => r.revenue > 0).sort((a, b) => pct(b) - pct(a)).slice(0, 6);

  return (
    <div className="animate-in space-y-5">
      <PageHeader
        eyebrow="Analisi economica"
        title="Margine"
        description="Quanto rende ogni centro, merceologia e operatore: fatturato meno costi, con lo stesso periodo e confronto della dashboard."
        actions={<PeriodFilter period={period} shown={shown} extra={{ vista: view }} />}
      />
      <CompareBanner start={shown.start} end={shown.end} compare={period.compare} compareStart={data?.compare_start ?? null} compareEnd={data?.compare_end ?? null} />
      <MissingYears years={data?.missing_years ?? []} />

      {/* The three views: links, so each one has its own URL. */}
      <FilterPills
        label="Viste"
        pills={(Object.keys(VIEWS) as View[]).map((key) => ({
          href: `/margini?${new URLSearchParams({ ...periodParams(period), vista: key }).toString()}`,
          label: VIEWS[key].label,
          count: !data ? undefined : key === "centri" ? data.centers.length : key === "merceologie" ? data.sectors.length : data.operators.length,
          active: key === view,
        }))}
      />

      {!data ? (
        <p className="text-sm text-neutral-500">Dati non disponibili.</p>
      ) : (
        <>
          <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <Metric
              dark
              label="Margine totale"
              value={compactEuro(totalMargin)}
              pill={vsTotal?.text}
              pillGood={vsTotal?.better ?? true}
              hint={`La somma dei margini di tutti i ${v.label.toLowerCase()}: ${formatEuro(totalMargin)}.${totalPrevious !== null ? ` ${compareLabel}: ${formatEuro(totalPrevious)}.` : ""}`}
            />
            <Metric
              label="Margine medio"
              value={totalRevenue ? `${((totalMargin / totalRevenue) * 100).toFixed(1).replace(".", ",")}%` : "—"}
              hint="Margine diviso fatturato: quanti euro restano ogni 100 fatturati."
            />
            <Metric label={v.cost} value={compactEuro(totalCost)} hint={`${v.costHint} Totale: ${formatEuro(totalCost)}.`} />
            <Metric label={`${v.label} in perdita`} value={String(losing.length)} pill={`su ${all.length}`} pillGood={losing.length === 0} />
          </section>

          <section className="grid gap-5 xl:grid-cols-[1.2fr_1fr]">
            <div className="panel p-5 sm:p-6">
              <p className="section-kicker">Margine per {v.one}</p>
              <h2 className="section-title">Confronto percentuale</h2>
              <div className="mt-7 space-y-5">
                {topPct.length === 0 && <p className="text-xs text-neutral-400">Nessun fatturato nel periodo.</p>}
                {topPct.map((r) => {
                  const value = Math.max(Math.min(pct(r), 100), 0);
                  return (
                    <div key={r.name}>
                      <div className="mb-2 flex items-center justify-between gap-3 text-[11px]">
                        <span className="truncate font-medium" title={r.name}>
                          {r.name}
                        </span>
                        <strong className="tabular-nums">{pct(r).toFixed(1).replace(".", ",")}%</strong>
                      </div>
                      {/* SVG bar: the width is an attribute, allowed by the CSP. */}
                      <svg viewBox="0 0 100 8" preserveAspectRatio="none" className="h-2 w-full" aria-hidden="true">
                        <rect width="100" height="8" rx="4" fill="#f5f5f5" />
                        <rect width={value} height="8" rx="4" fill="#3f9d5c" />
                      </svg>
                    </div>
                  );
                })}
              </div>
            </div>
            <ChartCard
              kicker="Struttura del margine"
              title={`Come si divide tra ${v.label.toLowerCase()}`}
              hint={`Ogni fetta è il margine di un ${v.one} sul totale dei margini positivi: i primi 5 e gli altri insieme. Chi è in perdita non ha una fetta.`}
            >
              <Donut rows={all.map((r) => ({ label: r.name, value: r.margin }))} centerLabel="margine" />
            </ChartCard>
          </section>

          <ListPanel
            kicker="Dettaglio"
            title={`Tutti i ${v.label.toLowerCase()}`}
            search={<SearchForm value={params.cerca} placeholder={`Cerca ${v.one}…`} keep={{ ...base, ordina: sort }} />}
            tabs={
              <FilterTabs
                label="Ordina per"
                tabs={(Object.keys(SORTS) as Sort[]).map((key) => ({
                  href: href({ ordina: key, ...(params.cerca ? { cerca: params.cerca } : {}) }),
                  label: SORTS[key],
                  active: key === sort,
                }))}
              />
            }
            empty={paged.items.length === 0 ? { title: "Nessun risultato", text: `Nessun ${v.one} con questi filtri.` } : undefined}
            footer={<Pager inPanel noun={v.label.toLowerCase()} page={paged.page} pages={paged.pages} total={paged.total} size={paged.size} params={{ ...base, ordina: sort, cerca: params.cerca }} />}
          >
            <table className="data-table">
              <thead>
                <tr>
                  <th>{v.one.charAt(0).toUpperCase() + v.one.slice(1)}</th>
                  <th>Fatturato</th>
                  <th>
                    <Hint align="left" text={v.costHint}>
                      {v.cost}
                    </Hint>
                  </th>
                  <th>Margine</th>
                  <th>Incidenza</th>
                  <th>
                    <Hint align="right" text={compareLabel ? `Variazione del margine rispetto a ${compareLabel}.` : "Scegli un confronto per vedere le variazioni."}>
                      Vs confronto
                    </Hint>
                  </th>
                </tr>
              </thead>
              <tbody>
                {paged.items.map((r) => (
                  <tr key={r.name}>
                    <td className="max-w-[16rem]">
                      <strong className="block truncate" title={r.name}>
                        {r.name}
                      </strong>
                    </td>
                    <td className="m-hide tabular-nums">{formatEuro(r.revenue)}</td>
                    <td className="tabular-nums">{formatEuro(r.cost)}</td>
                    <td className={`m-show ${r.margin < 0 ? "margin-down" : "margin-up"}`}>{formatEuro(r.margin)}</td>
                    <td className="tabular-nums">{r.revenue ? `${pct(r).toFixed(1).replace(".", ",")}%` : "—"}</td>
                    <td>{r.previous === null ? "—" : <Delta value={r.margin} previous={r.previous} compareLabel={compareLabel} align="right" />}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ListPanel>
        </>
      )}
    </div>
  );
}
