import EmptyState from "@/components/empty-state";
import { FilterBar, FilterField } from "@/components/filter-bar";
import Hint from "@/components/hint";
import PageHeader from "@/components/page-header";
import YearSelect from "@/components/year-select";
import { formatEuro } from "@/lib/format";
import { backendGet, requireUser } from "@/lib/session";
import type { Center, FicCategory } from "@/lib/types";
import { tableClass, tableWrapClass, tdClass, thClass, theadClass, trClass } from "@/lib/ui";

import CategoryChoice from "./category-choice";

type Props = { searchParams: Promise<{ anno?: string }> };

// The categories given to expenses on Fatture in Cloud (ADR-0007). The invoice
// text always weighs more: the category only decides for documents that name no
// center. It is chosen once, then applies on every sync.
export default async function CategoriesPage({ searchParams }: Props) {
  await requireUser({ roles: ["admin", "amministrazione"] });
  const year = Number((await searchParams).anno) || new Date().getFullYear();
  const [categories, centers] = await Promise.all([
    backendGet<FicCategory[]>(`/api/attribution/categories?year=${year}`),
    backendGet<Center[]>("/api/centers"),
  ]);
  const list = categories ?? [];
  const active = (centers ?? []).filter((center) => center.is_active);

  return (
    <>
      <PageHeader
        eyebrow="Configurazioni"
        title="Categorie FIC"
        description="Le categorie che date alle spese su Fatture in Cloud. Servono solo per le fatture che nel testo non nominano nessun centro: se il testo lo nomina, vale il testo."
      />
      <FilterBar>
        <FilterField label="Anno">
          <YearSelect value={year} />
        </FilterField>
      </FilterBar>
      {list.length === 0 ? (
        <EmptyState title={`Nessuna categoria nel ${year}`}>
          Le categorie arrivano con la sincronizzazione da Fatture in Cloud, per le spese che ne hanno una.
        </EmptyState>
      ) : (
        <div className={tableWrapClass}>
          <table className={tableClass}>
            <thead className={theadClass}>
              <tr>
                <th className={thClass}>Categoria</th>
                <th className={thClass}>Fornitori</th>
                <th className={`${thClass} text-right`}>Spese {year}</th>
                <th className={`${thClass} text-right`}>Decide su</th>
                <th className={thClass}>Centro</th>
              </tr>
            </thead>
            <tbody>
              {list.map((item) => (
                <tr key={item.category} className={trClass}>
                  <td className={`${tdClass} font-medium`}>{item.category}</td>
                  <td className={`${tdClass} max-w-xs text-sm`}>
                    <Hint
                      align="left"
                      text={item.suppliers.map((s) => (s.centers > 1 ? `${s.name} (lavora in ${s.centers} centri)` : s.name)).join(" · ")}
                    >
                      <span className="block min-w-0 truncate">
                        {item.suppliers[0]?.name ?? "—"}
                        {item.suppliers.length > 1 && ` +${item.suppliers.length - 1}`}
                      </span>
                      {item.suppliers.some((s) => s.centers > 1) && (
                        <span className="shrink-0 rounded-md bg-amber-100 px-1.5 text-xs font-bold text-amber-900">più centri</span>
                      )}
                    </Hint>
                  </td>
                  <td className={`${tdClass} text-right tabular-nums`}>
                    <Hint align="right" text={`${item.documents} spese con questa categoria`}>
                      {formatEuro(item.amount)}
                    </Hint>
                  </td>
                  <td className={`${tdClass} text-right tabular-nums`}>
                    <Hint align="right" text="Documenti in cui la categoria ha deciso il centro. Gli altri nominano il centro nel testo, che vale di più.">
                      {item.decided} su {item.documents}
                    </Hint>
                  </td>
                  <td className={tdClass}>
                    <CategoryChoice item={item} centers={active} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
