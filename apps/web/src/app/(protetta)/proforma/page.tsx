import Link from "next/link";

import { FilterPills, FilterTabs, SearchForm } from "@/components/filter-bar";
import Icon from "@/components/icons";
import ListPanel from "@/components/list-panel";
import PageHeader from "@/components/page-header";
import Pager, { pageOf } from "@/components/pager";
import StatusBadge, { type Tone } from "@/components/status-badge";
import YearSelect from "@/components/year-select";
import { formatDate, formatEuro } from "@/lib/format";
import { backendGet, requireUser } from "@/lib/session";
import { PROFORMA_STATUS_LABELS, type Proforma, type ProformaSettings, type ProformaStatus } from "@/lib/types";

import ProformaActions from "./proforma-actions";
import SettingsForm from "./settings-form";

type Props = { searchParams: Promise<{ anno?: string; vista?: string; stato?: string; cerca?: string; pagina?: string }> };

// The pipeline from the design prototype (ADR-0023): the columns of the
// proformas still open. Invoiced and cancelled ones live in the Archive, as a
// table.
const COLUMNS: { status: ProformaStatus; title: string }[] = [
  { status: "bozza", title: "Bozze" },
  { status: "emesso", title: "Emessi su FIC" },
  { status: "pagato", title: "Pagati, da fatturare" },
];
const ALL: ProformaStatus[] = ["bozza", "emesso", "pagato", "fatturato", "annullato"];
const TONE: Record<ProformaStatus, Tone> = { bozza: "muted", emesso: "outline", pagato: "dark", fatturato: "dark", annullato: "muted" };
// At most this many cards per column; the others are found with search or in
// the Archive.
const PER_COLUMN = 8;

export default async function ProformaPage({ searchParams }: Props) {
  await requireUser({ roles: ["admin", "amministrazione"] });
  const params = await searchParams;
  const year = Number(params.anno) || new Date().getFullYear();
  const view = params.vista === "archivio" ? "archivio" : "pipeline";
  const status = ALL.find((s) => s === params.stato);
  const search = (params.cerca ?? "").trim().toLowerCase();
  const [proformas, settings] = await Promise.all([
    backendGet<Proforma[]>(`/api/proforma?year=${year}`),
    backendGet<ProformaSettings>("/api/proforma-settings"),
  ]);
  const all = proformas ?? [];
  const matching = all.filter(
    (p) => !search || [p.operator_name, p.shopping_center, p.description, p.fic_number ?? ""].join(" ").toLowerCase().includes(search),
  );
  const open = matching.filter((p) => COLUMNS.some((c) => c.status === p.status));
  const archived = status ? matching.filter((p) => p.status === status) : matching;
  const paged = pageOf(archived, params.pagina);
  const href = (extra: Record<string, string>) => {
    const q = new URLSearchParams({ anno: String(year), ...extra });
    if (params.cerca) q.set("cerca", params.cerca);
    return `/proforma?${q}`;
  };

  return (
    <div className="animate-in">
      <PageHeader
        eyebrow="Amministrazione"
        title="Proforma"
        description="Segui ogni proforma dalla bozza all'emissione su Fatture in Cloud, al pagamento e alla fattura."
        actions={<YearSelect value={year} keep={{ vista: view === "archivio" ? "archivio" : undefined, cerca: params.cerca }} />}
      />

      <div className="mb-5 flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <FilterPills
          label="Vista"
          pills={[
            { href: href({}), label: "Pipeline", count: open.length, active: view === "pipeline" },
            { href: href({ vista: "archivio" }), label: "Archivio", count: matching.length, active: view === "archivio" },
          ]}
        />
        <SearchForm value={params.cerca} placeholder="Cerca proforma…" keep={{ anno: String(year), vista: view === "archivio" ? "archivio" : undefined }} />
      </div>

      {view === "pipeline" ? (
        <div className="grid gap-4 xl:grid-cols-3">
          {COLUMNS.map((column) => {
            const items = open.filter((p) => p.status === column.status);
            return (
              <section key={column.status} className="panel bg-neutral-50! p-3">
                <div className="mb-3 flex items-center justify-between px-2 py-1">
                  <div className="flex items-center gap-2">
                    <h2 className="text-sm font-semibold">{column.title}</h2>
                    <span className="rounded-md bg-neutral-950 px-1.5 py-0.5 text-[11px] font-semibold text-white">{items.length}</span>
                  </div>
                  <span className="text-xs font-semibold text-neutral-500 tabular-nums">
                    {formatEuro(items.reduce((sum, p) => sum + Number(p.amount_gross), 0))}
                  </span>
                </div>
                <div className="space-y-3">
                  {items.slice(0, PER_COLUMN).map((p) => (
                    <article key={p.id} className="metric-card p-4!">
                      <div className="flex items-start justify-between">
                        <div className="doc-icon">
                          <Icon name="proforma" size={15} />
                        </div>
                        <span className="text-[11px] text-neutral-500">scade {formatDate(p.due_date)}</span>
                      </div>
                      <p className="mt-4 truncate text-[11px] font-semibold text-neutral-500" title={p.description}>
                        {p.fic_number ? `n. ${p.fic_number} · ` : ""}
                        {p.shopping_center}
                      </p>
                      <Link href={`/contratti/${p.contract_id}`} className="hover:underline">
                        <h3 className="mt-1 truncate text-[15px] font-semibold">{p.operator_name}</h3>
                      </Link>
                      <div className="mt-5 flex flex-wrap items-center justify-between gap-2 border-t border-neutral-100 pt-4">
                        <div>
                          <strong className="text-base tabular-nums">{formatEuro(p.amount_gross)}</strong>
                          {/* A deposit already received from the bank statement (ADR-0009). */}
                          {p.status === "emesso" && Number(p.paid_amount) > 0 && (
                            <p className="text-[11px] font-semibold text-good-ink tabular-nums">incassati {formatEuro(p.paid_amount)}</p>
                          )}
                        </div>
                        <ProformaActions proforma={p} compact />
                      </div>
                    </article>
                  ))}
                  {items.length > PER_COLUMN && (
                    <Link
                      href={href({ vista: "archivio", stato: column.status })}
                      className="flex w-full items-center justify-center gap-2 rounded-xl border border-dashed border-neutral-300 py-3 text-xs font-semibold text-neutral-500 hover:bg-white"
                    >
                      Vedi tutti ({items.length}) <Icon name="freccia" size={14} />
                    </Link>
                  )}
                  {items.length === 0 && (
                    <p className="rounded-xl border border-dashed border-neutral-300 py-6 text-center text-xs font-semibold text-neutral-400">Nessun proforma</p>
                  )}
                </div>
              </section>
            );
          })}
        </div>
      ) : (
        <ListPanel
          kicker="Archivio"
          title={`Proforma del ${year}`}
          tabs={
            <FilterTabs
              label="Stato"
              tabs={[
                { href: href({ vista: "archivio" }), label: "Tutti", count: matching.length, active: !status },
                ...ALL.map((s) => ({
                  href: href({ vista: "archivio", stato: s }),
                  label: PROFORMA_STATUS_LABELS[s],
                  count: matching.filter((p) => p.status === s).length,
                  active: status === s,
                })),
              ]}
            />
          }
          empty={archived.length === 0 ? { title: "Nessun proforma", text: "I proforma si generano dal dettaglio di un contratto, con “Genera proforma”." } : undefined}
          footer={<Pager inPanel noun="proforma" page={paged.page} pages={paged.pages} total={paged.total} params={{ anno: String(year), vista: "archivio", stato: status, cerca: params.cerca }} />}
        >
          <table className="data-table">
            <thead>
              <tr>
                <th>Operatore</th>
                <th>Descrizione</th>
                <th>Scadenza</th>
                <th>Stato</th>
                <th className="text-right">Totale</th>
                <th>Azioni</th>
              </tr>
            </thead>
            <tbody>
              {paged.items.map((p) => (
                <tr key={p.id}>
                  <td className="max-w-[14rem]">
                    <Link href={`/contratti/${p.contract_id}`} className="hover:underline">
                      <strong className="block truncate">{p.operator_name}</strong>
                    </Link>
                    <small className="truncate">{p.shopping_center}</small>
                  </td>
                  <td className="m-hide max-w-xs">
                    <span className="block truncate" title={p.description}>
                      {p.description}
                    </span>
                  </td>
                  <td className="whitespace-nowrap">{formatDate(p.due_date)}</td>
                  <td>
                    <StatusBadge tone={TONE[p.status]}>{PROFORMA_STATUS_LABELS[p.status]}</StatusBadge>
                  </td>
                  <td className="m-show text-right font-semibold text-neutral-900 tabular-nums">{formatEuro(p.amount_gross)}</td>
                  <td>
                    <ProformaActions proforma={p} compact />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </ListPanel>
      )}

      {/* The proforma template is set once: it sits at the bottom, collapsed. */}
      {settings && (
        <div className="mt-8">
          <SettingsForm settings={settings} />
        </div>
      )}
    </div>
  );
}
