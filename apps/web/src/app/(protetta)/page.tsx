import Link from "next/link";
import { redirect } from "next/navigation";

import { ChartCard, Donut, KpiTile, Metric, MonthColumns, RankList, change, compactEuro } from "@/components/charts";
import CompareBanner from "@/components/compare-banner";
import Icon from "@/components/icons";
import MissingYears from "@/components/missing-years";
import PageHeader from "@/components/page-header";
import PeriodFilter from "@/components/period-filter";
import { formatEuro } from "@/lib/format";
import { homeFor } from "@/lib/navigation";
import { type PeriodParams, periodLabel, periodParams, periodQuery, resolvePeriod } from "@/lib/period";
import { backendGet, requireUser } from "@/lib/session";
import type { DashboardData } from "@/lib/types";

type Props = { searchParams: Promise<PeriodParams> };

// The dashboard (ADR-0021) with the "Centro di controllo" layout of the design
// prototype (ADR-0023): four numbers, the margin month by month with its
// breakdown alongside, the centers to watch and the progress against the
// comparison period, then the rankings. On the phone the order changes: on
// opening you see the four numbers (two per row) and the charts below; the
// period picker and the comparison box move below the charts.
export default async function DashboardPage({ searchParams }: Props) {
  // Even though the layout already checked: pages always run their own check,
  // because Next.js does not re-run the layout on every navigation.
  const user = await requireUser();
  // The operator role only sees the Spot section (ADR-0004).
  if (homeFor(user.role) !== "/") redirect(homeFor(user.role));

  const period = resolvePeriod(await searchParams);
  const data = await backendGet<DashboardData>(`/api/dashboard?${periodQuery(period)}`);
  const n = (value: string | null) => (value === null ? null : Number(value));
  // How the comparison period is named in the text: "anno prima (09/10/2024 –
  // 03/12/2025)".
  const compareLabel =
    data?.compare_start && data.compare_end
      ? `${period.compare === "anno" ? "anno prima" : "periodo prima"} (${periodLabel(data.compare_start, data.compare_end)})`
      : "";
  const shown = data ? { start: data.start, end: data.end } : { start: period.start, end: period.end };
  // "Vedi tutti" leads to the Margin section with the same period.
  const marginsHref = (vista: string, ordina?: string) =>
    `/margini?${new URLSearchParams({ ...periodParams(period), vista, ...(ordina ? { ordina } : {}) }).toString()}`;

  const header = (
    <PageHeader
      eyebrow="EyesOn"
      title="Centro di controllo"
      description="Fatturato, costi e margine dei centri nel periodo scelto, confrontati con un altro periodo."
      compactOnPhone
      actions={<PeriodFilter period={period} shown={shown} />}
    />
  );
  if (!data) {
    return (
      <div className="animate-in">
        {header}
        <p className="text-sm text-neutral-500">Dati non disponibili.</p>
      </div>
    );
  }

  const margin = Number(data.kpi.margin);
  const previous = n(data.kpi.previous_margin);
  const c = change(margin, previous);
  const unattributed = Number(data.kpi.unattributed_revenue) + Number(data.kpi.unattributed_cost);
  // The centers losing the most against the comparison: the first to look at.
  const worse = data.centers
    .filter((x) => x.previous_margin !== null)
    .map((x) => ({ ...x, diff: Number(x.margin) - Number(x.previous_margin) }))
    .filter((x) => x.diff < 0)
    .sort((a, b) => a.diff - b.diff)
    .slice(0, 4);
  // Progress: how much of the comparison period's margin is already reached.
  const progress = previous && previous > 0 ? Math.round((margin / previous) * 100) : null;

  return (
    <div className="animate-in flex flex-col gap-5">
      {header}
      {/* On the phone the filters first, then what you are looking at. */}
      <div className="panel p-4 md:hidden max-md:order-3">
        <p className="section-kicker mb-3">Periodo</p>
        <PeriodFilter period={period} shown={shown} />
      </div>
      <div className="max-md:order-3">
        <CompareBanner start={shown.start} end={shown.end} compare={period.compare} compareStart={data.compare_start} compareEnd={data.compare_end} />
        <MissingYears years={data.missing_years} />
      </div>

      <section className="grid grid-cols-2 gap-3 max-md:order-1 xl:grid-cols-4">
        <KpiTile
          label="Fatturato"
          value={Number(data.kpi.revenue)}
          previous={n(data.kpi.previous_revenue)}
          compareLabel={compareLabel}
          hint="Affitti delle postazioni fatturati agli operatori nel periodo (imponibile, note di credito tolte). Riaddebiti, servizi e fee a parte."
          footer={`+ altre voci ${formatEuro(data.kpi.other_revenue)}`}
        />
        <KpiTile
          dark
          label="Margine"
          value={margin}
          previous={previous}
          compareLabel={compareLabel}
          hint="Fatturato meno costi del periodo: fatture di acquisto e costi fissi della società."
          footer={previous !== null ? `${period.compare === "anno" ? "anno prima" : "periodo prima"}: ${formatEuro(previous)}` : undefined}
        />
        <KpiTile
          label="Costi"
          value={Number(data.kpi.cost)}
          previous={n(data.kpi.previous_cost)}
          higherIsBetter={false}
          compareLabel={compareLabel}
          hint={`Spazi pagati ai centri e agli altri fornitori, più i costi fissi della società (${formatEuro(data.kpi.fixed_cost)}).`}
          footer={`di cui costi fissi ${formatEuro(data.kpi.fixed_cost)} · altre voci ${formatEuro(data.kpi.other_cost)}`}
        />
        <Link href="/attribuzione" className="block">
          <Metric
            label="Non ancora su un centro"
            value={compactEuro(unattributed)}
            pill={unattributed !== 0 ? "Associa" : "Tutto ok"}
            pillGood={unattributed === 0}
            hint={`Vendite ${formatEuro(data.kpi.unattributed_revenue)} e acquisti ${formatEuro(data.kpi.unattributed_cost)} senza centro. Spese generali a parte: ${formatEuro(data.kpi.overhead_cost)}.`}
            footer={`spese generali ${formatEuro(data.kpi.overhead_cost)}`}
            className="h-full hover:border-neutral-300"
          />
        </Link>
      </section>

      <section className="grid gap-5 max-md:order-2 xl:grid-cols-[1.65fr_1fr]">
        <ChartCard kicker="Andamento del periodo" title="Margine mese per mese" hint="Fatturato meno costi di ogni mese. La colonna grigia è lo stesso mese del periodo di confronto.">
          <div className="-mt-1 mb-6 flex flex-wrap items-baseline gap-3">
            <strong className="text-3xl tracking-[-.05em] tabular-nums">{formatEuro(margin)}</strong>
            {c && <span className={`text-xs font-semibold ${c.better ? "text-neutral-950" : "text-neutral-400"}`}>{c.text}</span>}
            {previous !== null && <span className="text-xs text-neutral-400">vs {period.compare === "anno" ? "anno prima" : "periodo prima"}</span>}
          </div>
          <MonthColumns
            id="mesi"
            compareLabel={period.compare === "anno" ? "stesso mese, anno prima" : "mese corrispondente, periodo prima"}
            months={data.months.map((m) => ({ month: m.month, margin: Number(m.margin), previous: n(m.previous_margin), partial: m.partial }))}
          />
        </ChartCard>
        <ChartCard kicker="Composizione" title="Margine per merceologia" hint="Come si divide il margine tra le merceologie, in proporzione ai ricavi.">
          <Donut centerLabel="margine" rows={data.sectors.map((s) => ({ label: s.name, value: Number(s.margin) }))} />
        </ChartCard>
      </section>

      <section className="grid gap-5 max-md:order-4 xl:grid-cols-[1.3fr_1fr]">
        <div className="panel overflow-hidden">
          <div className="flex items-center justify-between border-b border-neutral-100 p-5">
            <div>
              <p className="section-kicker">Attenzione richiesta</p>
              <h2 className="section-title">Centri che perdono margine</h2>
            </div>
            <Link href={marginsHref("centri", "peggio")} className="text-button">
              Vedi tutti <Icon name="freccia" size={14} />
            </Link>
          </div>
          {worse.length === 0 ? (
            <p className="px-5 py-8 text-center text-xs text-neutral-400">
              {previous === null ? "Scegli un confronto per vedere chi perde margine." : "Nessun centro perde margine rispetto al confronto."}
            </p>
          ) : (
            worse.map((row, i) => (
              <div key={row.id} className="flex items-center gap-4 border-b border-neutral-100 px-5 py-4 last:border-0">
                <div className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${i === 0 ? "bg-neutral-900 text-white" : "bg-neutral-100"}`}>
                  <Icon name="centri" size={16} />
                </div>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs font-semibold">{row.name}</p>
                  <p className="mt-1 truncate text-[11px] text-neutral-400">margine {formatEuro(row.margin)}</p>
                </div>
                <div className="text-right">
                  <p className="text-xs font-semibold tabular-nums">−{formatEuro(Math.abs(row.diff))}</p>
                  <p className="mt-1 text-[10px] text-neutral-400">{change(Number(row.margin), Number(row.previous_margin))?.text}</p>
                </div>
              </div>
            ))
          )}
        </div>
        <div className="panel p-5">
          <div className="flex items-center justify-between">
            <div>
              <p className="section-kicker">Rispetto al confronto</p>
              <h2 className="section-title">Avanzamento del margine</h2>
            </div>
            {c && <span className="rounded-full bg-neutral-100 px-2 py-1 text-[10px] font-medium">{c.better ? "Sopra" : "Sotto"}</span>}
          </div>
          {progress === null ? (
            <p className="mt-8 text-xs leading-5 text-neutral-500">Scegli un periodo di confronto per vedere a che punto è il margine.</p>
          ) : (
            <>
              <div className="mt-8 flex items-end justify-between">
                <strong className="text-4xl tracking-[-.06em] tabular-nums">{progress}%</strong>
                <span className="text-xs text-neutral-400 tabular-nums">
                  {compactEuro(margin)} / {compactEuro(previous ?? 0)}
                </span>
              </div>
              {/* SVG bar: the width is an attribute, allowed by the CSP. */}
              <svg viewBox="0 0 100 8" preserveAspectRatio="none" className="mt-5 h-2 w-full" aria-hidden="true">
                <rect width="100" height="8" rx="4" fill="#f5f5f5" />
                <rect width={Math.min(progress, 100)} height="8" rx="4" fill="#3f9d5c" />
              </svg>
              <p className="mt-6 border-t border-neutral-100 pt-5 text-xs leading-5 text-neutral-500">
                {margin >= (previous ?? 0) ? (
                  <>
                    Il margine supera quello del confronto di <strong className="text-neutral-950">{formatEuro(margin - (previous ?? 0))}</strong>.
                  </>
                ) : (
                  <>
                    Mancano <strong className="text-neutral-950">{formatEuro((previous ?? 0) - margin)}</strong> per arrivare al margine del confronto.
                  </>
                )}
              </p>
            </>
          )}
        </div>
      </section>

      <section className="grid gap-5 max-md:order-4 xl:grid-cols-3">
        <ChartCard kicker="Classifica" title="Margine per centro" hint="Fatturato del centro meno quanto pagato al centro, nel periodo.">
          <RankList
            compareLabel={compareLabel}
            moreHref={marginsHref("centri")}
            valueHint="margine"
            rows={[...data.centers].sort((a, b) => Number(b.margin) - Number(a.margin)).map((x) => ({ label: x.name, value: Number(x.margin), previous: n(x.previous_margin) }))}
          />
        </ChartCard>
        <ChartCard kicker="Classifica" title="Margine per merceologia" hint="Affitti di ogni merceologia meno la loro parte dei costi dei centri, in proporzione ai ricavi.">
          <RankList
            compareLabel={compareLabel}
            moreHref={marginsHref("merceologie")}
            valueHint="margine"
            rows={[...data.sectors].sort((a, b) => Number(b.margin) - Number(a.margin)).map((s) => ({ label: s.name, value: Number(s.margin), previous: n(s.previous_margin) }))}
          />
        </ChartCard>
        <ChartCard kicker="Classifica" title="Margine per operatore" hint="Ricavi dell'operatore meno la sua parte dei costi di ogni centro, in proporzione ai ricavi che porta in quel centro.">
          <RankList
            compareLabel={compareLabel}
            moreHref={marginsHref("operatori")}
            valueHint="margine"
            rows={data.operators.map((o) => ({ label: o.name, value: Number(o.margin), previous: n(o.previous_margin) }))}
          />
        </ChartCard>
      </section>
    </div>
  );
}
