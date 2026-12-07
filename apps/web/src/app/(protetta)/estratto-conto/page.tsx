import Link from "next/link";

import { FilterTabs, SearchForm } from "@/components/filter-bar";
import Icon from "@/components/icons";
import ListPanel from "@/components/list-panel";
import PageHeader from "@/components/page-header";
import Pager, { pageOf } from "@/components/pager";
import StatusBadge from "@/components/status-badge";
import YearSelect from "@/components/year-select";
import { formatDate, formatEuro } from "@/lib/format";
import { backendGet, requireUser } from "@/lib/session";
import type { BankMovement, CostCategory, CostItem, OpenItems } from "@/lib/types";

import MovementMatch from "./movement-match";
import OpenItemsTiles from "./open-items";
import UploadForm from "./upload-form";

type Props = { searchParams: Promise<{ anno?: string; solo?: string; cerca?: string; pagina?: string }> };

// Bank statement (ADR-0009) as in the design prototype (ADR-0023): the balance
// of the loaded movements with income and outgoings, the reconciliation status
// (matched payments), the boxes to collect and to pay, which go down with every
// match, and the list of movements.
export default async function BankStatementPage({ searchParams }: Props) {
  await requireUser({ roles: ["admin", "amministrazione"] });
  const params = await searchParams;
  const year = Number(params.anno) || new Date().getFullYear();
  const view = params.solo === "da-abbinare" || params.solo === "uscite" || params.solo === "abbinati" ? params.solo : "";
  const search = (params.cerca ?? "").trim().toLowerCase();
  // All the movements of the year: summaries and tabs are computed here.
  const [movements, toCollect, toPay, costItems, categories] = await Promise.all([
    backendGet<BankMovement[]>(`/api/bank/movements?year=${year}`),
    backendGet<OpenItems>("/api/bank/open-items?side=in"),
    backendGet<OpenItems>("/api/bank/open-items?side=out"),
    // The fixed cost installments the outgoing movements can pay (ADR-0022).
    backendGet<CostItem[]>(`/api/bank/cost-items?year=${year}`),
    backendGet<CostCategory[]>("/api/costs/categories"),
  ]);
  const all = movements ?? [];
  const matching = all.filter((m) => !search || m.description.toLowerCase().includes(search));
  // A payment to match: money in, not yet linked to anything.
  const open = (m: BankMovement) => Number(m.amount) > 0 && !m.matched;
  // An outgoing movement to match: to an expense or a fixed cost (ADR-0022).
  const openOut = (m: BankMovement) => Number(m.amount) < 0 && !m.matched;
  const found =
    view === "da-abbinare" ? matching.filter(open) : view === "uscite" ? matching.filter(openOut) : view === "abbinati" ? matching.filter((m) => m.matched) : matching;
  const paged = pageOf(found, params.pagina);
  const income = all.filter((m) => Number(m.amount) > 0).reduce((sum, m) => sum + Number(m.amount), 0);
  const outgoing = all.filter((m) => Number(m.amount) < 0).reduce((sum, m) => sum + Number(m.amount), 0);
  const incomes = all.filter((m) => Number(m.amount) > 0);
  const matched = incomes.filter((m) => m.matched).length;
  const percent = incomes.length ? Math.round((matched / incomes.length) * 100) : 100;
  const tab = (value: string) => {
    const q = new URLSearchParams({ anno: String(year) });
    if (value) q.set("solo", value);
    if (params.cerca) q.set("cerca", params.cerca);
    return `/estratto-conto?${q}`;
  };

  return (
    <div className="animate-in">
      <PageHeader
        eyebrow="Contabilità"
        title="Estratto conto"
        description="Movimenti, saldi, abbinamento a fatture e proforma, e quello che resta da incassare e da pagare."
        actions={
          <>
            <YearSelect value={year} keep={{ solo: view, cerca: params.cerca }} />
            <a href="#carica" className="primary-button">
              <Icon name="piu" size={15} />
              Carica estratto conto
            </a>
          </>
        }
      />

      <section className="mb-5 grid gap-5 xl:grid-cols-[1.4fr_1fr]">
        <div className="rounded-2xl bg-neutral-950 p-6 text-white sm:p-8">
          <div className="flex items-start justify-between">
            <div>
              <p className="text-[9px] font-semibold tracking-[.15em] text-neutral-500 uppercase">Saldo dei movimenti {year}</p>
              <strong className="mt-3 block text-4xl tracking-[-.05em] tabular-nums">{formatEuro(income + outgoing)}</strong>
            </div>
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-white/10">
              <Icon name="banca" />
            </div>
          </div>
          <div className="mt-10 grid grid-cols-2 gap-6 border-t border-neutral-800 pt-5">
            <div>
              <span className="text-[10px] text-neutral-500">Entrate {year}</span>
              <strong className="mt-1 block text-sm tabular-nums">+ {formatEuro(income)}</strong>
            </div>
            <div>
              <span className="text-[10px] text-neutral-500">Uscite {year}</span>
              <strong className="mt-1 block text-sm tabular-nums">− {formatEuro(Math.abs(outgoing))}</strong>
            </div>
          </div>
        </div>
        <div className="panel p-6">
          <div className="flex items-center justify-between">
            <div>
              <p className="section-kicker">Riconciliazione</p>
              <h2 className="section-title">Incassi abbinati</h2>
            </div>
            <strong className="text-2xl tabular-nums">{percent}%</strong>
          </div>
          {/* SVG bar: the width is an attribute, allowed by the CSP. */}
          <svg viewBox="0 0 100 8" preserveAspectRatio="none" className="mt-7 h-2 w-full" aria-hidden="true">
            <rect width="100" height="8" rx="4" fill="#f5f5f5" />
            <rect width={percent} height="8" rx="4" fill="#3f9d5c" />
          </svg>
          <div className="mt-6 flex justify-between text-xs">
            <span className="text-neutral-500">{matched} abbinati</span>
            <span className="font-semibold">{incomes.length - matched} da abbinare</span>
          </div>
          <Link href={tab("da-abbinare")} className="secondary-button mt-6 w-full">
            Abbina ora
          </Link>
        </div>
      </section>

      {/* To collect and to pay: two boxes, the detail in a pop-up (ADR-0009). */}
      <OpenItemsTiles incoming={toCollect} outgoing={toPay} />

      <ListPanel
        kicker="Conto operativo"
        title={`Movimenti del ${year}`}
        search={<SearchForm value={params.cerca} placeholder="Cerca movimento…" keep={{ anno: String(year), solo: view }} />}
        tabs={
          <FilterTabs
            label="Movimenti"
            tabs={[
              { href: tab(""), label: "Tutti", count: matching.length, active: !view },
              { href: tab("da-abbinare"), label: "Entrate da abbinare", count: matching.filter(open).length, active: view === "da-abbinare" },
              { href: tab("uscite"), label: "Uscite da abbinare", count: matching.filter(openOut).length, active: view === "uscite" },
              { href: tab("abbinati"), label: "Abbinati", count: matching.filter((m) => m.matched).length, active: view === "abbinati" },
            ]}
          />
        }
        empty={
          found.length === 0
            ? {
                title: all.length === 0 ? `Nessun movimento nel ${year}` : "Nessun risultato",
                text: all.length === 0 ? "Carica il file esportato dall'home banking." : "Prova a modificare la ricerca o la scheda.",
              }
            : undefined
        }
        footer={<Pager inPanel noun="movimenti" page={paged.page} pages={paged.pages} total={paged.total} params={{ anno: String(year), solo: view, cerca: params.cerca }} />}
      >
        <table className="data-table">
          <thead>
            <tr>
              <th>Data</th>
              <th>Descrizione</th>
              <th>Tipo</th>
              <th>Importo</th>
              <th>Stato</th>
              <th>Abbinato a</th>
            </tr>
          </thead>
          <tbody>
            {paged.items.map((m) => {
              const positive = Number(m.amount) > 0;
              return (
                <tr key={m.id}>
                  <td className="whitespace-nowrap">{formatDate(m.booking_date)}</td>
                  <td className="max-w-md">
                    <strong className="block truncate" title={m.description}>
                      {m.description}
                    </strong>
                  </td>
                  <td>{positive ? "Entrata" : "Uscita"}</td>
                  <td className={`m-show font-semibold whitespace-nowrap tabular-nums ${positive ? "text-neutral-950!" : ""}`}>
                    {positive ? "+ " : "− "}
                    {formatEuro(Math.abs(Number(m.amount)))}
                  </td>
                  <td>
                    {m.matched ? <StatusBadge tone="dark">Abbinato</StatusBadge> : <StatusBadge tone="outline">Da abbinare</StatusBadge>}
                  </td>
                  <td>
                    <MovementMatch movement={m} incoming={toCollect?.items ?? []} outgoing={toPay?.items ?? []} costItems={costItems ?? []} categories={categories ?? []} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </ListPanel>

      <div className="mt-5">
        <UploadForm />
      </div>
    </div>
  );
}
