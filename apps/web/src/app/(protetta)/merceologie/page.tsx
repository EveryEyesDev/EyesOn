import { FilterBar, FilterField, SearchInput } from "@/components/filter-bar";
import PageHeader from "@/components/page-header";
import Pager, { pageOf } from "@/components/pager";
import YearSelect from "@/components/year-select";
import { formatEuro } from "@/lib/format";
import { backendGet, requireUser } from "@/lib/session";
import type { OperatorSector as Operator, Sector } from "@/lib/types";
import { cardClass, inputClass, tableClass, tdClass, thClass, theadClass, trClass } from "@/lib/ui";

import OperatorSector from "./operator-sector";
import SectorForm from "./sector-form";

type Props = { searchParams: Promise<{ anno?: string; cerca?: string; mostra?: string; pagina?: string }> };

// Which operators to show in the table: all, those with lines still without a
// sector, or those of one sector (to correct it).
const SHOW_MISSING = "da-scegliere";

// Sectors (ADR-0025). Two ways to recognise them, in this order:
// 1. the brand written in the line ("VELLUTO", "Ambra"): it applies line by
//    line, so an operator with several brands has several sectors;
// 2. the sector chosen once for the operator, for lines without a brand.
// The center has nothing to do with it: the centers' keywords always decide
// that.
export default async function SectorsPage({ searchParams }: Props) {
  await requireUser({ roles: ["admin", "amministrazione"] });
  const params = await searchParams;
  const year = Number(params.anno) || new Date().getFullYear();
  const search = (params.cerca ?? "").trim().toLowerCase();
  const show = params.mostra ?? "";
  const [sectors, operators] = await Promise.all([
    backendGet<Sector[]>("/api/sectors"),
    backendGet<Operator[]>(`/api/sectors/operators?year=${year}`),
  ]);
  const list = sectors ?? [];
  const missing = (operators ?? []).filter((o) => o.lines_without_sector > 0);
  const shown = (operators ?? []).filter(
    (o) =>
      (!search || o.name.toLowerCase().includes(search)) &&
      (!show || (show === SHOW_MISSING ? o.lines_without_sector > 0 : String(o.sector_id) === show)),
  );
  const paged = pageOf(shown, params.pagina);

  return (
    <>
      <PageHeader
        eyebrow="Configurazioni"
        title="Merceologie"
        description="Cosa vende ogni postazione. Si riconosce dall'insegna scritta in fattura; per chi non la scrive, si sceglie una volta per l'operatore."
      />
      <div className="space-y-8">
        <section className={cardClass}>
          <h2 className="section-title mb-4">Nuova merceologia</h2>
          <SectorForm />
        </section>

        <section className={cardClass}>
          <h2 className="section-title">Merceologie e insegne</h2>
          <ul className="mt-2 divide-y divide-neutral-200">
            {list.map((sector) => (
              <li key={sector.id} className="py-4">
                <SectorForm sector={sector} />
              </li>
            ))}
            {list.length === 0 && <li className="py-4 text-sm text-neutral-500">Nessuna merceologia: aggiungine una qui sopra.</li>}
          </ul>
        </section>

        <section className={cardClass}>
          <h2 className="section-title">Operatori del {year}</h2>
          <p className="mb-4 text-sm text-neutral-500">
            {missing.length === 0
              ? "Tutte le righe d'affitto hanno una merceologia."
              : `${missing.length} operatori hanno righe senza merceologia: scegli la loro una volta sola.`}{" "}
            La scelta si salva appena cambi il menu e si può correggere quando vuoi.
          </p>
          <FilterBar>
            <FilterField label="Anno">
              <YearSelect value={year} />
            </FilterField>
            <FilterField label="Cerca operatore">
              <SearchInput defaultValue={params.cerca ?? ""} placeholder="Operatore o insegna…" />
            </FilterField>
            <FilterField label="Mostra">
              <select name="mostra" defaultValue={show} className={`${inputClass} w-64`}>
                <option value="">Tutti gli operatori</option>
                <option value={SHOW_MISSING}>Con righe senza merceologia</option>
                {list.map((sector) => (
                  <option key={sector.id} value={sector.id}>
                    {sector.name}
                  </option>
                ))}
              </select>
            </FilterField>
          </FilterBar>
          <div className="-mx-5 overflow-x-auto border-b border-line sm:-mx-6">
            <table className={tableClass}>
              <thead className={theadClass}>
                <tr>
                  <th className={thClass}>Operatore</th>
                  <th className={`${thClass} text-right`}>Affitti {year}</th>
                  <th className={`${thClass} text-right`}>Righe senza merceologia</th>
                  <th className={thClass}>Merceologia dell&apos;operatore</th>
                </tr>
              </thead>
              <tbody>
                {paged.items.map((operator) => (
                  <tr key={operator.counterparty_id} className={trClass}>
                    <td className={`${tdClass} font-medium`}>{operator.name}</td>
                    <td className={`${tdClass} text-right tabular-nums`}>{formatEuro(operator.revenue)}</td>
                    <td className={`${tdClass} text-right tabular-nums`}>
                      {operator.lines_without_sector > 0 ? (
                        <span className="font-medium">
                          {operator.lines_without_sector} su {operator.lines}
                        </span>
                      ) : (
                        <span className="text-neutral-400">0</span>
                      )}
                    </td>
                    <td className={tdClass}>
                      <OperatorSector counterpartyId={operator.counterparty_id} sectorId={operator.sector_id} sectors={list} />
                    </td>
                  </tr>
                ))}
                {shown.length === 0 && (
                  <tr className={trClass}>
                    <td colSpan={4} className={`${tdClass} text-neutral-500`}>
                      Nessun operatore con questi filtri.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          <Pager
            page={paged.page}
            pages={paged.pages}
            total={paged.total}
            params={{ anno: String(year), cerca: params.cerca, mostra: params.mostra }}
          />
        </section>
      </div>
    </>
  );
}
