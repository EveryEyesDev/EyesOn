import { FilterTabs, SearchForm } from "@/components/filter-bar";
import FixedToggle from "@/components/fixed-toggle";
import ListPanel from "@/components/list-panel";
import PageHeader from "@/components/page-header";
import Pager, { pageOf } from "@/components/pager";
import StatusBadge from "@/components/status-badge";
import YearSelect from "@/components/year-select";
import { formatDate, formatEuro } from "@/lib/format";
import { backendGet, requireUser } from "@/lib/session";
import { KIND_LABELS, POSITION_LABELS, STATUS_LABELS, type Contract, type Position } from "@/lib/types";

// Below this threshold the expiry is highlighted.
const EXPIRING_DAYS = 14;
const DAY_MS = 24 * 60 * 60 * 1000;

type Params = { anno?: string; tipo?: string; cerca?: string; pagina?: string; contratti?: string };

function daysLeft(endDate: string): number {
  const end = new Date(`${endDate}T23:59:59`);
  return Math.ceil((end.getTime() - Date.now()) / DAY_MS);
}

// Spots and markets (ADR-0025). Two lists:
// - contracts under a year and markets entered in the app (the operator role
//   sees them too);
// - for the office, the temporary spaces and markets derived from the invoices
//   (the same positions as the Positions page), so the page says something even
//   before the contracts are in the app.
export default async function SpotPage({ searchParams }: { searchParams: Promise<Params> }) {
  const user = await requireUser();
  const staff = user.role !== "operatore";
  const params = await searchParams;
  const year = Number(params.anno) || new Date().getFullYear();
  const kind = params.tipo === "temporaneo" || params.tipo === "natale" || params.tipo === "a-mano" ? params.tipo : "";
  const search = (params.cerca ?? "").trim().toLowerCase();

  const [spots, positions] = await Promise.all([
    backendGet<Contract[]>("/api/spot"),
    staff ? backendGet<Position[]>(`/api/positions?year=${year}`) : Promise.resolve([] as Position[]),
  ]);
  const contracts = pageOf(spots ?? [], params.contratti, 12);
  const matchingInvoices = (positions ?? [])
    .filter((p) => p.kind !== "fisso")
    .filter((p) => !search || [p.operator, p.center, p.brand ?? "", p.sector ?? ""].join(" ").toLowerCase().includes(search));
  const fromInvoices = matchingInvoices
    .filter((p) => !kind || (kind === "a-mano" ? p.chosen : p.kind === kind))
    .sort((a, b) => (b.end ?? "").localeCompare(a.end ?? ""));
  const tab = (value: string) => {
    const q = new URLSearchParams({ anno: String(year) });
    if (value) q.set("tipo", value);
    if (params.cerca) q.set("cerca", params.cerca);
    return `/spot?${q}`;
  };
  const paged = pageOf(fromInvoices, params.pagina);
  const filters = { anno: String(year), tipo: kind, cerca: params.cerca };

  return (
    <div className="animate-in space-y-5">
      <PageHeader
        eyebrow="Postazioni temporanee"
        title="Spot e mercatini"
        description="Le postazioni temporanee e i mercatini di Natale: dai contratti del gestionale e dalle fatture."
        actions={staff ? <YearSelect value={year} keep={{ tipo: kind, cerca: params.cerca }} /> : undefined}
      />

      <ListPanel
        kicker="Dai contratti del gestionale"
        title="Spot e mercatini in corso o futuri"
        empty={contracts.total === 0 ? { title: "Nessun contratto di spot o mercatino in corso", text: "Compaiono qui appena inseriti nella sezione Contratti." } : undefined}
        footer={<Pager inPanel noun="contratti" name="contratti" page={contracts.page} pages={contracts.pages} total={contracts.total} size={contracts.size} params={{ ...filters, pagina: params.pagina }} />}
      >
        <table className="data-table">
          <thead>
            <tr>
              <th>Operatore</th>
              <th>Centro</th>
              <th>Tipo</th>
              <th>Periodo</th>
              <th>Stato</th>
              <th className="text-right">Scade tra</th>
            </tr>
          </thead>
          <tbody>
            {contracts.items.map((spot) => {
              const left = daysLeft(spot.end_date);
              return (
                <tr key={spot.id}>
                  <td>
                    <strong title={spot.location ?? undefined}>{spot.operator_name}</strong>
                  </td>
                  <td>
                    <strong>{spot.shopping_center}</strong>
                  </td>
                  <td>{KIND_LABELS[spot.kind]}</td>
                  <td className="whitespace-nowrap">
                    {formatDate(spot.start_date)} – {formatDate(spot.end_date)}
                  </td>
                  <td>
                    <StatusBadge tone={spot.status === "firmato" ? "dark" : "muted"}>{STATUS_LABELS[spot.status]}</StatusBadge>
                  </td>
                  <td className="m-show text-right">
                    <StatusBadge tone={left <= EXPIRING_DAYS ? "dark" : "muted"}>{left <= 0 ? "oggi" : `${left} giorni`}</StatusBadge>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </ListPanel>

      {staff && (
        <ListPanel
          kicker="Dalle fatture"
          title={`Spazi temporanei e mercatini del ${year}`}
          search={<SearchForm value={params.cerca} placeholder="Cerca operatore, centro, insegna…" keep={{ anno: String(year), tipo: kind }} />}
          tabs={
            <FilterTabs
              label="Tipo"
              tabs={[
                { href: tab(""), label: "Spot e mercatini", count: matchingInvoices.length, active: !kind },
                { href: tab("temporaneo"), label: POSITION_LABELS.temporaneo, count: matchingInvoices.filter((p) => p.kind === "temporaneo").length, active: kind === "temporaneo" },
                { href: tab("natale"), label: POSITION_LABELS.natale, count: matchingInvoices.filter((p) => p.kind === "natale").length, active: kind === "natale" },
                { href: tab("a-mano"), label: "Segnati a mano", count: matchingInvoices.filter((p) => p.chosen).length, active: kind === "a-mano" },
              ]}
            />
          }
          empty={paged.total === 0 ? { title: "Nessuno spot o mercatino nelle fatture", text: "Cambia anno o ricerca." } : undefined}
          footer={<Pager inPanel noun="postazioni" page={paged.page} pages={paged.pages} total={paged.total} params={{ ...filters, contratti: params.contratti }} />}
        >
          <table className="data-table">
            <thead>
              <tr>
                <th>Operatore</th>
                <th>Centro</th>
                <th>Tipo</th>
                <th>Periodo</th>
                <th className="text-right">Fatturato {year}</th>
              </tr>
            </thead>
            <tbody>
              {paged.items.map((p, index) => (
                <tr key={`${p.counterparty_id}-${p.center_id}-${p.brand}-${index}`}>
                  <td className="max-w-xs">
                    <strong className="block truncate" title={p.operator}>
                      {p.operator}
                    </strong>
                    {p.brand && <small>{p.brand}</small>}
                  </td>
                  <td>
                    <strong>{p.center}</strong>
                  </td>
                  <td>
                    {/* Temporary spaces: only the Fixed/Temporary choice; if
                        the import gets it wrong, "Fisso" moves them among the
                        fixed positions (ADR-0025). Markets stay as they are. */}
                    {p.kind === "temporaneo" ? <FixedToggle position={p} /> : <StatusBadge tone={p.ongoing ? "outline" : "muted"}>{POSITION_LABELS[p.kind]}</StatusBadge>}
                    {p.ongoing && <span className="mt-1 block text-xs text-neutral-500">in corso</span>}
                  </td>
                  <td className="whitespace-nowrap">{p.start && p.end ? `${formatDate(p.start)} – ${formatDate(p.end)}` : "senza date"}</td>
                  <td className="m-show text-right font-semibold text-neutral-900 tabular-nums">{formatEuro(p.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </ListPanel>
      )}
    </div>
  );
}
