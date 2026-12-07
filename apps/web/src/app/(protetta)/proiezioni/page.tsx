import Link from "next/link";
import { redirect } from "next/navigation";

import { ChartCard, change, compactEuro, CumulativeColumns, Delta, Metric, RankList, Waterfall } from "@/components/charts";
import { SearchForm } from "@/components/filter-bar";
import ListPanel from "@/components/list-panel";
import MissingYears from "@/components/missing-years";
import PageHeader from "@/components/page-header";
import Pager, { pageOf } from "@/components/pager";
import YearSelect from "@/components/year-select";
import { formatDate, formatEuro } from "@/lib/format";
import { homeFor } from "@/lib/navigation";
import { backendGet, requireUser } from "@/lib/session";
import type { Center, Projections } from "@/lib/types";

import FixedCosts from "./fixed-costs";

type Params = { anno?: string; vista?: string; centro?: string; pagina?: string };

const n = Number;

// "vendite € 120K − acquisti € 80K": how a margin comes about (ADR-0021).
function split(revenue: string, cost: string): string {
  return `vendite ${formatEuro(revenue)} − acquisti ${formatEuro(cost)}`;
}

// Projections (ADR-0021) with the layout of the Projections page of the design
// prototype (ADR-0023): the view picker at the top, four numbers, the
// month-by-month chart and "come si arriva" alongside. Margin = sales −
// purchases; profit = margin − the company's fixed costs.
export default async function ProjectionsPage({ searchParams }: { searchParams: Promise<Params> }) {
  const user = await requireUser({ roles: ["admin", "amministrazione"] });
  if (homeFor(user.role) !== "/") redirect(homeFor(user.role));
  const params = await searchParams;
  const year = Number(params.anno) || new Date().getFullYear();
  const view = params.vista === "natale" ? "natale" : "anno";

  // The center search: if the text points to a single center (or spells it out
  // in full) the whole page is about that center; if it points to more than
  // one, the centers table shows only those.
  const search = (params.centro ?? "").trim();
  const centers = (await backendGet<Center[]>("/api/centers")) ?? [];
  const needle = search.toLowerCase();
  const matches = needle ? centers.filter((c) => c.name.toLowerCase().includes(needle)) : [];
  const chosen = matches.find((c) => c.name.toLowerCase() === needle) ?? (matches.length === 1 ? matches[0] : undefined);
  const data = await backendGet<Projections>(`/api/projections?year=${year}${chosen ? `&center=${chosen.id}` : ""}`);
  const keep = { anno: String(year), centro: search };

  return (
    <div className="animate-in space-y-5">
      <PageHeader
        eyebrow="Pianificazione"
        title={chosen ? `Proiezioni · ${chosen.name}` : "Proiezioni"}
        description="Dove arriverà il margine a fine anno e quanto renderanno i mercatini di Natale, dalle fatture e dai contratti."
        actions={<YearSelect value={year} keep={{ vista: view === "natale" ? "natale" : undefined, centro: search }} />}
      />

      {/* Like the prototype's "Scenario attivo" panel: what you are looking at. */}
      <div className="panel flex flex-col justify-between gap-5 p-5 lg:flex-row lg:items-center">
        <div>
          <p className="section-kicker">Vista attiva</p>
          <h2 className="section-title">{chosen ? `Previsione di ${chosen.name}` : "Previsione di tutti i centri"}</h2>
        </div>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          <SearchForm name="centro" list="elenco-centri" value={search} placeholder="Cerca un centro (vuoto = tutti)" keep={{ anno: String(year), vista: view === "natale" ? "natale" : undefined }} />
          <datalist id="elenco-centri">
            {centers.map((c) => (
              <option key={c.id} value={c.name} />
            ))}
          </datalist>
          <nav aria-label="Viste" className="flex rounded-xl bg-neutral-100 p-1">
            {[
              ["anno", "Fine anno"],
              ["natale", "Mercatini di Natale"],
            ].map(([key, label]) => (
              <Link
                key={key}
                href={`/proiezioni?${new URLSearchParams({ ...keep, vista: key })}`}
                aria-current={view === key ? "page" : undefined}
                className={`rounded-lg px-4 py-2 text-[11px] font-semibold whitespace-nowrap transition-all ${
                  view === key ? "bg-white text-neutral-950 shadow-sm" : "text-neutral-400 hover:text-neutral-900"
                }`}
              >
                {label}
              </Link>
            ))}
          </nav>
        </div>
      </div>

      {search && !chosen && (
        <p className="panel px-5 py-3 text-xs text-neutral-600">
          {matches.length === 0
            ? `Nessun centro contiene «${search}»: sotto vedi tutti i centri.`
            : `${matches.length} centri contengono «${search}»: i totali sono di tutti i centri, la tabella mostra solo quelli trovati. Scegline uno dall'elenco per la previsione di quel centro.`}
        </p>
      )}

      {data && <MissingYears years={data.missing_years} />}

      {!data ? (
        <p className="text-sm text-neutral-500">Dati non disponibili.</p>
      ) : view === "anno" ? (
        <YearEnd data={data} />
      ) : (
        <Christmas data={data} />
      )}
    </div>
  );

  function YearEnd({ data }: { data: Projections }) {
    const found = !chosen && matches.length > 1 ? data.centers.filter((c) => matches.some((m) => m.id === c.id)) : data.centers;
    const rows = pageOf(found, params.pagina, 12);
    const who = chosen ? chosen.name : "tutti i centri";
    const previousLabel = `anno ${data.year - 1} intero`;
    const noFixedCosts = !chosen && n(data.fixed_costs) === 0;
    const c = change(n(data.forecast_margin), n(data.previous_margin));
    return (
      <div className="space-y-5">
        <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <Metric
            dark
            label="Margine previsto al 31/12"
            value={compactEuro(n(data.forecast_margin))}
            pill={c?.text}
            pillGood={c?.better ?? true}
            hint={`Vendite previste meno acquisti previsti: già fatturato + contratti firmati da fatturare + stima delle postazioni fisse senza contratto. ${split(data.forecast_revenue, data.forecast_cost)}. ${previousLabel}: ${formatEuro(data.previous_margin)}.`}
            footer={`${data.year - 1}: ${formatEuro(data.previous_margin)}`}
          />
          <Metric
            label="Margine già fatturato"
            value={compactEuro(n(data.actual.margin))}
            pill={`${compactEuro(n(data.actual.advance_margin))} anticipo`}
            pillGood={false}
            hint={`Vendite meno acquisti delle fatture che riguardano il ${data.year}, per competenza (una fattura di dicembre per gennaio conta a gennaio). ${split(data.actual.revenue, data.actual.cost)}. L'anticipo è la parte per i mesi ancora da venire.`}
            footer={split(data.actual.revenue, data.actual.cost)}
          />
          <Metric
            label="Contratti firmati da fatturare"
            value={compactEuro(n(data.contracts.margin))}
            pill={`${data.contracts.count} contratti`}
            pillGood={data.contracts.count > 0}
            hint={`La parte dei contratti firmati che cade nell'anno e non è ancora coperta da fatture. ${split(data.contracts.revenue, data.contracts.cost)}. In trattativa altri ${formatEuro(data.pending.margin)} (${data.pending.count}).`}
            footer={`in trattativa ${formatEuro(data.pending.margin)} (${data.pending.count})`}
          />
          <Metric
            label="Stima postazioni fisse"
            value={compactEuro(n(data.estimate.margin))}
            pill={`${data.estimate.count} postazioni`}
            pillGood={false}
            hint={`Postazioni fisse in corso senza contratto: continuano con lo stesso ricavo al giorno fino al 31/12; l'acquisto segue il rapporto acquisti/vendite del centro. È una stima. ${split(data.estimate.revenue, data.estimate.cost)}.`}
            footer="stima, senza contratto"
          />
        </section>

        {data.contracts.count + data.pending.count === 0 && (
          <p className="panel px-5 py-3 text-xs text-neutral-600">
            Nel gestionale non ci sono ancora contratti per il {data.year}: la previsione si regge sulle fatture e sulla stima delle postazioni fisse. Inserendo i
            contratti diventa più precisa.
          </p>
        )}

        <section className="grid gap-5 xl:grid-cols-[1.7fr_1fr]">
          <ChartCard
            kicker="Forecast annuale"
            title="Margine accumulato e previsione"
            hint={`Ogni colonna è il margine dall'inizio dell'anno fino a quel mese, per competenza, di ${who}. L'ultima colonna è il previsto al 31/12.`}
          >
            <CumulativeColumns
              id="cumulato"
              year={data.year}
              forecast={n(data.forecast_margin)}
              months={data.months.map((m) => ({
                month: m.month,
                margin: n(m.margin),
                previous: n(m.previous_margin),
                beforePrevious: n(m.before_previous_margin),
                future: m.future,
              }))}
            />
          </ChartCard>
          {chosen ? (
            <ChartCard kicker="Come si arriva al 31/12" title="Margine del centro" hint="Già fatturato, più i contratti, più la stima. I costi fissi sono della società, non di un centro: qui non si tolgono.">
              <Waterfall
                id="cascata"
                steps={[
                  { label: "già fatturato", value: n(data.actual.margin), kind: "start", hint: split(data.actual.revenue, data.actual.cost) },
                  { label: "contratti firmati", value: n(data.contracts.margin), kind: "plus", hint: split(data.contracts.revenue, data.contracts.cost) },
                  { label: "stima fisse", value: n(data.estimate.margin), kind: "estimate", hint: split(data.estimate.revenue, data.estimate.cost) },
                  { label: "margine previsto", value: n(data.forecast_margin), kind: "total", hint: split(data.forecast_revenue, data.forecast_cost) },
                ]}
              />
            </ChartCard>
          ) : (
            <ChartCard
              kicker="Driver del modello"
              title="Dal margine all'utile"
              hint="Margine già fatturato, più contratti e stima: è il margine previsto. Tolti i costi fissi della società resta l'utile."
              action={<FixedCosts year={data.year} />}
            >
              <Waterfall
                id="cascata"
                steps={[
                  { label: "già fatturato", value: n(data.actual.margin), kind: "start", hint: split(data.actual.revenue, data.actual.cost) },
                  { label: "contratti firmati", value: n(data.contracts.margin), kind: "plus", hint: split(data.contracts.revenue, data.contracts.cost) },
                  { label: "stima fisse", value: n(data.estimate.margin), kind: "estimate", hint: split(data.estimate.revenue, data.estimate.cost) },
                  { label: "costi fissi", value: n(data.fixed_costs), kind: "minus", hint: `I costi della sezione Costi fissi che cadono nel ${data.year}, ricorrenti e occasionali. Anno prima: ${formatEuro(data.previous_fixed_costs)}.` },
                  { label: "utile previsto", value: n(data.net_profit), kind: "total", hint: "Margine previsto meno i costi fissi della società." },
                ]}
              />
              {noFixedCosts && (
                <p className="mt-4 border-t border-neutral-100 pt-4 text-xs leading-5 text-neutral-500">
                  Nessun costo fisso nel {data.year}: per ora l&apos;utile è uguale al margine. Si aggiungono nella sezione Costi fissi.
                </p>
              )}
            </ChartCard>
          )}
        </section>

        <p className="text-[11px] text-neutral-400">
          Previsione di {who} calcolata il {formatDate(data.today)} con le fatture importate e i contratti del gestionale. Margine = vendite − acquisti. Confronto:{" "}
          {previousLabel} ({formatEuro(data.previous_margin)}).
        </p>

        {!chosen && (
          <ListPanel
            kicker="Per centro"
            title="Margine previsto per centro"
            footer={<Pager inPanel noun="centri" page={rows.page} pages={rows.pages} total={rows.total} size={rows.size} params={{ ...keep, vista: "anno" }} />}
            empty={found.length === 0 ? { title: "Nessun centro", text: "Nessun dato per l'anno scelto." } : undefined}
          >
            <table className="data-table">
              <thead>
                <tr>
                  <th>Centro</th>
                  <th className="text-right">Già fatturato</th>
                  <th className="text-right">Contratti</th>
                  <th className="text-right">Stima</th>
                  <th className="text-right">Previsto 31/12</th>
                  <th className="text-right">{data.year - 1}</th>
                  <th className="text-right">Variazione</th>
                </tr>
              </thead>
              <tbody>
                {rows.items.map((row) => (
                  <tr key={row.id}>
                    <td className="max-w-[16rem]">
                      <Link
                        href={`/proiezioni?${new URLSearchParams({ anno: String(data.year), vista: "anno", centro: row.name })}`}
                        className="hover:underline"
                        title={`Vedi la previsione di ${row.name}`}
                      >
                        <strong className="block truncate">{row.name}</strong>
                      </Link>
                    </td>
                    <td className="m-hide text-right tabular-nums">{formatEuro(row.actual_margin)}</td>
                    <td className="text-right tabular-nums">{formatEuro(row.contracts_margin)}</td>
                    <td className="text-right tabular-nums">{formatEuro(row.estimate_margin)}</td>
                    <td className={`m-show text-right ${Number(row.forecast_margin) < 0 ? "margin-down" : "margin-up"}`}>{formatEuro(row.forecast_margin)}</td>
                    <td className="text-right tabular-nums">{row.previous_margin === null ? "—" : formatEuro(row.previous_margin)}</td>
                    <td className="text-right">
                      <Delta value={n(row.forecast_margin)} previous={row.previous_margin === null ? null : n(row.previous_margin)} compareLabel={previousLabel} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ListPanel>
        )}
      </div>
    );
  }

  function Christmas({ data }: { data: Projections }) {
    const c = data.christmas;
    const contracts = c.signed + c.pending;
    const fromContracts = c.centers.filter((row) => row.source === "contratti").length;
    const fromInvoices = c.centers.length - fromContracts;
    const shown = !chosen && matches.length > 1 ? c.centers.filter((row) => matches.some((m) => m.id === row.id)) : c.centers;
    const [startYear] = c.season.split("/");
    const vs = change(n(c.forecast_margin), n(c.previous_margin));
    return (
      <div className="space-y-5">
        <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <Metric
            dark
            label="Margine previsto dei mercatini"
            value={compactEuro(n(c.forecast_margin))}
            pill={vs?.text}
            pillGood={vs?.better ?? true}
            hint={`Somma dei centri: dai contratti dove ci sono, altrimenti dalle fatture della stagione. Natale prima: ${formatEuro(c.previous_margin)}.`}
            footer={`${fromContracts} centri dai contratti · ${fromInvoices} dalle fatture`}
          />
          <Metric
            label="Contratti di Natale firmati"
            value={`${c.signed} su ${contracts}`}
            pill={contracts ? `${c.pending} in trattativa` : "nessuno"}
            pillGood={contracts > 0}
            footer={contracts ? `margine contratti ${formatEuro(c.margin)}` : "nessun contratto di Natale nel gestionale"}
          />
          <Metric
            label="Extra di Natale"
            value={compactEuro(n(c.extra))}
            hint="Quanto rende in più il Natale nei contratti: per le fisse il prezzo di Natale meno quello normale, per spot e mercatini tutto il margine."
            footer="dai contratti del gestionale"
          />
          <Metric
            label="Margine già fatturato"
            value={compactEuro(n(c.invoiced_margin))}
            hint="Vendite meno acquisti delle righe di Natale già nelle fatture della stagione (da ottobre a gennaio)."
            footer={`stagione prima: ${formatEuro(c.previous_margin)}`}
          />
        </section>

        <section className="grid gap-5 xl:grid-cols-[1.7fr_1fr]">
          <ChartCard
            kicker={`Natale ${c.season} · ${formatDate(c.start)} – ${formatDate(c.end)}`}
            title="Margine previsto per centro"
            hint="Per ogni centro: dai contratti di Natale se ci sono, altrimenti dalle fatture della stagione. Accanto la variazione rispetto al Natale prima."
          >
            <RankList
              limit={12}
              compareLabel="Natale prima"
              valueHint="margine previsto"
              rows={shown.map((row) => ({
                label: row.source === "contratti" ? `${row.name} · ${row.signed} firmati${row.pending ? `, ${row.pending} da chiudere` : ""}` : `${row.name} · dalle fatture`,
                value: n(row.forecast_margin),
                previous: row.previous_margin === null ? null : n(row.previous_margin),
              }))}
            />
            {shown.length === 0 && <p className="text-xs text-neutral-400">Nessun contratto e nessuna fattura di Natale per questa stagione.</p>}
          </ChartCard>
          {/* How it is computed, in three steps: no number without an explanation. */}
          <div className="panel p-5 sm:p-6">
            <p className="section-kicker">Driver del modello</p>
            <h2 className="section-title">Come si calcola</h2>
            <ol className="mt-6 space-y-5 text-xs leading-5 text-neutral-500">
              <li>
                <strong className="text-neutral-950">1. Contratti.</strong> Se un centro ha contratti di Natale nel gestionale (mercatini o periodi di Natale, firmati o
                in trattativa) il margine previsto è vendite − acquisti di quei contratti: tutto il contratto per spot e mercatini, solo le
                settimane di Natale per le postazioni fisse dell&apos;anno.
              </li>
              <li>
                <strong className="text-neutral-950">2. Fatture.</strong> Se non ne ha, vale quello già fatturato nella stagione: le righe delle fatture da ottobre{" "}
                {startYear} a gennaio che parlano di Natale, casette o mercatini, o il cui periodo comprende il 25/12 (anche il dicembre delle postazioni fisse).
              </li>
              <li>
                <strong className="text-neutral-950">3. Confronto.</strong> Accanto, il margine delle stesse righe nella stagione prima. Se è tutto zero la stagione non è
                ancora cominciata e non ci sono contratti.
              </li>
            </ol>
          </div>
        </section>
      </div>
    );
  }
}
