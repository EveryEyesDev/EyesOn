import Link from "next/link";

import { ChartCard, Donut, Metric, MobileBars, change, compactEuro, shortEuro } from "@/components/charts";
import EmptyState from "@/components/empty-state";
import ListPanel from "@/components/list-panel";
import PageHeader from "@/components/page-header";
import StatusBadge from "@/components/status-badge";
import YearSelect from "@/components/year-select";
import { formatDate, formatEuro } from "@/lib/format";
import { FREQUENCIES } from "@/lib/costs";
import { backendGet, requireUser } from "@/lib/session";
import type { CostCategory, FixedCost, FixedCosts } from "@/lib/types";

import { Categories, CostRowActions, NewCost } from "./cost-actions";
import { ImportPdf } from "./import-pdf";

const MONTHS = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"];

type Props = { searchParams: Promise<{ anno?: string }> };

// The company's fixed costs (ADR-0022): salaries, office, consultants... The
// expenses that do not come from the centers' invoices. Recurring (with
// frequency, start and end) or one-off, each with its own category. The year
// total is taken off the margin in Projections (profit).
export default async function FixedCostsPage({ searchParams }: Props) {
  await requireUser({ roles: ["admin", "amministrazione"] });
  const params = await searchParams;
  const year = Number(params.anno) || new Date().getFullYear();
  const [data, categories] = await Promise.all([
    backendGet<FixedCosts>(`/api/costs?year=${year}`),
    backendGet<CostCategory[]>("/api/costs/categories"),
  ]);
  const cats = categories ?? [];

  const header = (
    <PageHeader
      eyebrow="Amministrazione"
      title="Costi fissi"
      description="Le spese della società che non arrivano dalle fatture dei centri: stipendi, ufficio, consulenti. Nelle Proiezioni si tolgono dal margine per avere l'utile."
      actions={
        <>
          <YearSelect value={year} />
          <ImportPdf categories={cats} />
          <NewCost categories={cats} />
        </>
      }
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

  const total = Number(data.total);
  const previous = Number(data.previous_total);
  const c = previous > 0 ? change(total, previous, false) : null;
  const recurring = data.costs.filter((cost) => cost.kind === "ricorrente");
  const once = data.costs.filter((cost) => cost.kind === "occasionale");
  const sum = (costs: FixedCost[]) => costs.reduce((acc, cost) => acc + Number(cost.year_total), 0);

  return (
    <div className="animate-in flex flex-col gap-5">
      {header}

      <section className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Metric
          dark
          label={`Costi fissi del ${year}`}
          value={compactEuro(total)}
          pill={c?.text}
          pillGood={c?.better ?? true}
          hint={`Tutti i costi che cadono nel ${year}: ${formatEuro(total)}. Anno prima: ${formatEuro(previous)}.`}
        />
        <Metric label="In media al mese" value={compactEuro(total / 12)} hint={`Il totale dell'anno diviso 12: ${formatEuro(total / 12)}.`} />
        <Metric
          label="Ricorrenti"
          value={compactEuro(sum(recurring))}
          pill={`${recurring.length}`}
          hint={`${recurring.length} costi che si ripetono, ${formatEuro(sum(recurring))} nel ${year}.`}
        />
        <Metric
          label="Occasionali"
          value={compactEuro(sum(once))}
          pill={`${once.length}`}
          hint={`${once.length} costi una tantum, ${formatEuro(sum(once))} nel ${year}.`}
        />
      </section>

      {data.costs.length === 0 ? (
        <EmptyState title={`Nessun costo fisso nel ${year}`}>
          Aggiungi stipendi, affitti, consulenze e le altre spese della società con &laquo;Nuovo costo&raquo;. Nelle{" "}
          <Link href={`/proiezioni?anno=${year}`} className="font-semibold text-neutral-700 underline underline-offset-4">
            Proiezioni
          </Link>{" "}
          si tolgono dal margine.
        </EmptyState>
      ) : (
        <>
          <section className="grid gap-5 xl:grid-cols-[1.4fr_1fr]">
            <ChartCard kicker="Andamento" title="Mese per mese" hint="Quanto cade in ogni mese: le rate dei ricorrenti più gli occasionali.">
              <MobileBars
                id="costi-mesi"
                label="Costi fissi mese per mese"
                className=""
                rows={data.months.map((amount, i) => ({
                  key: String(i),
                  label: MONTHS[i],
                  bars: [{ to: Number(amount), color: "#3f9d5c" }],
                  value: shortEuro(Number(amount)),
                }))}
              />
            </ChartCard>
            <ChartCard kicker="Composizione" title="Per categoria" hint="Come si dividono i costi dell'anno tra le categorie.">
              <Donut rows={data.categories.map((cat) => ({ label: cat.name, value: Number(cat.total) }))} centerLabel={`costi ${year}`} />
            </ChartCard>
          </section>

          <ListPanel kicker="Elenco" title={`Costi del ${year}`}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Costo</th>
                  <th>Categoria</th>
                  <th>Tipo</th>
                  <th>Quando</th>
                  <th className="text-right">Importo</th>
                  <th className="text-right">Nel {year}</th>
                  <th className="text-right">Azioni</th>
                </tr>
              </thead>
              <tbody>
                {data.costs.map((cost) => (
                  <tr key={cost.id}>
                    <td className="max-w-[18rem]">
                      <strong className="block truncate" title={cost.description}>
                        {cost.description}
                      </strong>
                      {cost.notes && (
                        <small className="truncate" title={cost.notes}>
                          {cost.notes}
                        </small>
                      )}
                    </td>
                    <td>{cost.category}</td>
                    <td>
                      <StatusBadge tone={cost.kind === "ricorrente" ? "dark" : "muted"}>
                        {cost.kind === "ricorrente"
                          ? FREQUENCIES.find((f) => f.value === cost.frequency)?.label ?? "Ricorrente"
                          : cost.source === "f24"
                            ? "F24"
                            : cost.source === "busta_paga"
                              ? "Busta paga"
                              : "Una volta"}
                      </StatusBadge>
                    </td>
                    <td className="whitespace-nowrap text-sm">
                      {cost.kind === "occasionale"
                        ? formatDate(cost.start_date)
                        : `dal ${formatDate(cost.start_date)}${cost.end_date ? ` al ${formatDate(cost.end_date)}` : ", senza fine"}`}
                      {cost.kind === "ricorrente" && cost.next_date && <small>prossimo: {formatDate(cost.next_date)}</small>}
                    </td>
                    <td className="text-right tabular-nums">{formatEuro(cost.amount)}</td>
                    <td className="m-show text-right font-semibold text-neutral-900 tabular-nums">{formatEuro(cost.year_total)}</td>
                    <td>
                      <CostRowActions cost={cost} categories={cats} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ListPanel>
        </>
      )}

      <section className="panel p-5 sm:p-6">
        <p className="section-kicker">Categorie</p>
        <h2 className="section-title mb-3">Le categorie dei costi</h2>
        <Categories categories={cats} />
      </section>
    </div>
  );
}
