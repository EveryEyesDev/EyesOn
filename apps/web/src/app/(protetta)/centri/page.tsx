import EmptyState from "@/components/empty-state";
import { FilterPills, SearchForm } from "@/components/filter-bar";
import Icon from "@/components/icons";
import PageHeader from "@/components/page-header";
import Pager, { pageOf } from "@/components/pager";
import YearSelect from "@/components/year-select";
import { todayIso } from "@/lib/period";
import { backendGet, requireUser } from "@/lib/session";
import type { Center, Counterparty, DashboardData, Position } from "@/lib/types";

import CentersGrid, { type CenterFigures } from "./centers-grid";

type Props = { searchParams: Promise<{ anno?: string; stato?: string; cerca?: string; pagina?: string }> };

const PER_PAGE = 12;

// Shopping centers as cards (ADR-0023): for each one the margin of the chosen
// year, the change on the year before (same period), how much it weighs on the
// margin of all centers, positions, contracts and the keywords used to
// recognise it in invoices. Most profitable first.
export default async function CentersPage({ searchParams }: Props) {
  await requireUser({ roles: ["admin", "amministrazione"] });
  const params = await searchParams;
  const today = todayIso();
  const thisYear = Number(today.slice(0, 4));
  const year = Number(params.anno) || thisYear;
  const state = params.stato === "attivi" || params.stato === "disattivati" ? params.stato : "";
  const search = (params.cerca ?? "").trim().toLowerCase();
  // The current year up to today, compared with the same period of the year
  // before; past years in full.
  const end = year === thisYear ? today : `${year}-12-31`;
  const [centers, suppliers, dashboard, positions] = await Promise.all([
    backendGet<Center[]>("/api/centers"),
    backendGet<Counterparty[]>("/api/counterparties?supplier=true"),
    backendGet<DashboardData>(`/api/dashboard?start=${year}-01-01&end=${end}&compare=anno`),
    backendGet<Position[]>(`/api/positions?year=${year}`),
  ]);

  const totalMargin = (dashboard?.centers ?? []).reduce((sum, c) => sum + Math.max(Number(c.margin), 0), 0);
  const figures: Record<number, CenterFigures> = {};
  for (const c of dashboard?.centers ?? []) {
    figures[c.id] = {
      revenue: Number(c.revenue),
      margin: Number(c.margin),
      previous: c.previous_margin === null ? null : Number(c.previous_margin),
      share: totalMargin > 0 ? Math.max(Number(c.margin), 0) / totalMargin : 0,
      positions: 0,
    };
  }
  for (const p of positions ?? []) {
    if (figures[p.center_id]) figures[p.center_id].positions += 1;
  }

  const all = centers ?? [];
  // Search on name, city, keywords and supplier.
  const matching = all.filter(
    (c) => !search || [c.name, c.city ?? "", c.keywords, c.supplier_name ?? ""].join(" ").toLowerCase().includes(search),
  );
  const found = matching
    .filter((c) => (state === "attivi" ? c.is_active : state === "disattivati" ? !c.is_active : true))
    .sort((a, b) => (figures[b.id]?.margin ?? 0) - (figures[a.id]?.margin ?? 0));
  const paged = pageOf(found, params.pagina, PER_PAGE);
  const tab = (value: string) => {
    const q = new URLSearchParams({ anno: String(year) });
    if (value) q.set("stato", value);
    if (params.cerca) q.set("cerca", params.cerca);
    return `/centri?${q}`;
  };

  return (
    <div className="animate-in">
      <PageHeader
        eyebrow="Anagrafiche"
        title="Centri commerciali"
        description="Tutti i centri in cui EyesOn ha postazioni, dal più redditizio, con i numeri dell'anno."
        actions={
          <>
            <YearSelect value={year} keep={{ stato: state, cerca: params.cerca }} />
            <a href="#nuovo-centro" className="primary-button">
              <Icon name="piu" size={15} />
              Nuovo centro
            </a>
          </>
        }
      />
      <div className="mb-5 flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <FilterPills
          label="Stato dei centri"
          pills={[
            { href: tab(""), label: "Tutti", count: matching.length, active: !state },
            { href: tab("attivi"), label: "Attivi", count: matching.filter((c) => c.is_active).length, active: state === "attivi" },
            { href: tab("disattivati"), label: "Disattivati", count: matching.filter((c) => !c.is_active).length, active: state === "disattivati" },
          ]}
        />
        <SearchForm value={params.cerca} placeholder="Cerca centro…" keep={{ anno: String(year), stato: state }} className="sm:w-64" />
      </div>
      {found.length === 0 && search ? (
        <EmptyState title="Nessun risultato">Prova a modificare la ricerca.</EmptyState>
      ) : (
        <>
          <CentersGrid centers={paged.items} figures={figures} suppliers={suppliers ?? []} year={year} offset={(paged.page - 1) * PER_PAGE} />
          <Pager noun="centri" page={paged.page} pages={paged.pages} total={paged.total} size={paged.size} params={{ anno: String(year), stato: state, cerca: params.cerca }} />
        </>
      )}
    </div>
  );
}
