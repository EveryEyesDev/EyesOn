import Link from "next/link";

import { Metric, compactEuro } from "@/components/charts";
import { FilterTabs, SearchForm } from "@/components/filter-bar";
import Icon from "@/components/icons";
import ListPanel from "@/components/list-panel";
import PageHeader from "@/components/page-header";
import Pager, { pageOf } from "@/components/pager";
import StatusBadge, { type Tone } from "@/components/status-badge";
import YearSelect from "@/components/year-select";
import { formatDate, formatEuro } from "@/lib/format";
import { backendGet, requireUser } from "@/lib/session";
import { KIND_LABELS, STATUS_LABELS, type Contract, type ContractStatus } from "@/lib/types";

type Props = { searchParams: Promise<{ anno?: string; stato?: string; cerca?: string; pagina?: string }> };

const STATUSES = Object.keys(STATUS_LABELS) as ContractStatus[];
const TONE: Record<ContractStatus, Tone> = { firmato: "dark", da_firmare: "outline", bozza: "muted", annullato: "muted" };
const DAY_MS = 24 * 60 * 60 * 1000;

// How many days are left until the contract ends.
function daysLeft(endDate: string): number {
  return Math.ceil((new Date(`${endDate}T23:59:59`).getTime() - Date.now()) / DAY_MS);
}

// The year's contracts as in the Contracts page of the design prototype
// (ADR-0023): four numbers at the top, then the archive with search, status
// tabs, table and pages in a single panel.
export default async function ContractsPage({ searchParams }: Props) {
  await requireUser({ roles: ["admin", "amministrazione"] });
  const params = await searchParams;
  const year = Number(params.anno) || new Date().getFullYear();
  const status = STATUSES.find((s) => s === params.stato);
  const search = (params.cerca ?? "").trim().toLowerCase();
  const contracts = (await backendGet<Contract[]>(`/api/contracts?year=${year}`)) ?? [];
  const matching = contracts.filter(
    (c) => !search || [c.operator_name, c.shopping_center, c.location ?? ""].join(" ").toLowerCase().includes(search),
  );
  const found = status ? matching.filter((c) => c.status === status) : matching;
  const paged = pageOf(found, params.pagina);
  const signed = contracts.filter((c) => c.status === "firmato");
  // Signed contracts that end in the next 90 days: to renew or free up.
  const expiring = signed.filter((c) => {
    const left = daysLeft(c.end_date);
    return left >= 0 && left <= 90;
  });
  const sale = signed.reduce((total, c) => total + Number(c.totals.sale), 0);
  const tab = (value: string) => {
    const q = new URLSearchParams({ anno: String(year) });
    if (value) q.set("stato", value);
    if (params.cerca) q.set("cerca", params.cerca);
    return `/contratti?${q}`;
  };

  return (
    <div className="animate-in">
      <PageHeader
        eyebrow="Documenti legali"
        title="Contratti"
        description="Le postazioni affittate agli operatori, con periodi, prezzi e stato della firma."
        actions={
          <>
            <YearSelect value={year} keep={{ stato: status, cerca: params.cerca }} />
            <Link href="/contratti/modelli" className="secondary-button">
              <Icon name="contratti" size={15} />
              Modelli
            </Link>
            <Link href="/contratti/nuovo" className="primary-button">
              <Icon name="piu" size={15} />
              Nuovo contratto
            </Link>
          </>
        }
      />

      <section className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Metric label="Contratti firmati" value={String(signed.length)} pill={contracts.length ? `${Math.round((signed.length / contracts.length) * 100)}%` : null} />
        <Metric dark label="In firma" value={String(contracts.filter((c) => c.status === "da_firmare").length)} pill={`${contracts.filter((c) => c.status === "bozza").length} bozze`} />
        <Metric label="Scadenze 90 gg" value={String(expiring.length)} pill={expiring.length ? "Priorità" : null} />
        <Metric label="Vendita firmata" value={compactEuro(sale)} hint={`IVA esclusa: ${formatEuro(sale)}.`} />
      </section>

      <ListPanel
        kicker="Archivio"
        title={`Contratti del ${year}`}
        search={<SearchForm value={params.cerca} placeholder="Cerca contratto…" keep={{ anno: String(year), stato: status }} />}
        tabs={
          <FilterTabs
            label="Stato del contratto"
            tabs={[
              { href: tab(""), label: "Tutti", count: matching.length, active: !status },
              ...STATUSES.map((s) => ({ href: tab(s), label: STATUS_LABELS[s], count: matching.filter((c) => c.status === s).length, active: status === s })),
            ]}
          />
        }
        empty={
          found.length === 0
            ? {
                title: contracts.length === 0 ? `Nessun contratto nel ${year}` : "Nessun risultato",
                text: contracts.length === 0 ? "Crea il primo con “Nuovo contratto”." : "Prova a modificare la ricerca o lo stato.",
              }
            : undefined
        }
        footer={<Pager inPanel noun="contratti" page={paged.page} pages={paged.pages} total={paged.total} params={{ anno: String(year), stato: status, cerca: params.cerca }} />}
      >
        <table className="data-table">
          <thead>
            <tr>
              <th>Operatore</th>
              <th>Centro</th>
              <th>Tipologia</th>
              <th>Scadenza</th>
              <th>Stato</th>
              <th>Vendita</th>
              <th>Utile</th>
            </tr>
          </thead>
          <tbody>
            {paged.items.map((contract) => (
              <tr key={contract.id}>
                <td className="max-w-[16rem]">
                  <Link href={`/contratti/${contract.id}`} className="hover:underline">
                    <strong className="block truncate">{contract.operator_name}</strong>
                  </Link>
                  {contract.location && <small className="truncate">{contract.location}</small>}
                </td>
                <td>
                  <strong>{contract.shopping_center}</strong>
                </td>
                <td>{KIND_LABELS[contract.kind]}</td>
                <td>
                  <span className="flex items-center gap-2 whitespace-nowrap">
                    <Icon name="calendario" size={14} />
                    {formatDate(contract.end_date)}
                  </span>
                </td>
                <td>
                  <StatusBadge tone={TONE[contract.status]}>{STATUS_LABELS[contract.status]}</StatusBadge>
                </td>
                <td className="tabular-nums">{formatEuro(contract.totals.sale)}</td>
                <td className={`m-show ${Number(contract.totals.margin) < 0 ? "margin-down" : "margin-up"}`}>{formatEuro(contract.totals.margin)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </ListPanel>
    </div>
  );
}
