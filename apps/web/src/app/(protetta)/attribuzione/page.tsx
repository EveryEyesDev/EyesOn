import Link from "next/link";
import type { ReactNode } from "react";

import EmptyState from "@/components/empty-state";
import { FilterBar, FilterField, FilterTabs } from "@/components/filter-bar";
import Hint from "@/components/hint";
import PageHeader from "@/components/page-header";
import Pager, { pageOf } from "@/components/pager";
import YearSelect from "@/components/year-select";
import { formatDate, formatEuro } from "@/lib/format";
import { backendGet, requireUser } from "@/lib/session";
import type { Center, Counterparty, CounterpartyRule, ReviewLine, UnassignedDocument } from "@/lib/types";
import { tableClass, tableWrapClass, tdClass, thClass, theadClass, trClass } from "@/lib/ui";

import AssignRow from "./assign-row";
import Rules from "./rules";

type Props = { searchParams: Promise<{ anno?: string; pagina?: string; righe?: string; tipo?: string }> };

// The queue of documents the system could not attribute to a center (ADR-0007):
// the first time they are assigned by hand, then the rule does it on its own.
export default async function AttributionPage({ searchParams }: Props) {
  await requireUser({ roles: ["admin", "amministrazione"] });
  const params = await searchParams;
  const year = Number(params.anno) || new Date().getFullYear();
  const [documents, centers, review, rules, parties] = await Promise.all([
    backendGet<UnassignedDocument[]>(`/api/attribution/unassigned?year=${year}`),
    backendGet<Center[]>("/api/centers"),
    backendGet<ReviewLine[]>(`/api/attribution/review?year=${year}`),
    backendGet<CounterpartyRule[]>("/api/attribution/rules"),
    backendGet<Counterparty[]>("/api/counterparties"),
  ]);
  const active = (centers ?? []).filter((center) => center.is_active);
  // Sales or purchases: the filter lives in the URL.
  const direction = params.tipo === "issued" || params.tipo === "received" ? params.tipo : "";
  const all = documents ?? [];
  const shown = direction ? all.filter((doc) => doc.direction === direction) : all;
  const tab = (value: string) => {
    const q = new URLSearchParams({ anno: String(year) });
    if (value) q.set("tipo", value);
    return `/attribuzione?${q}`;
  };
  // Paginated lists: with real data there are hundreds of documents.
  const docs = pageOf(shown, params.pagina, 12);
  const lines = pageOf(review ?? [], params.righe);

  return (
    <>
      <PageHeader
        eyebrow="Configurazioni"
        title="Da associare"
        description="Fatture che non citano nessun centro e la cui controparte non ha ancora una regola. Dalla più grande."
      />
      <FilterBar>
        <FilterField label="Anno">
          <YearSelect value={year} keep={{ tipo: direction }} />
        </FilterField>
      </FilterBar>
      {all.length > 0 && (
        <div className="mb-4">
          <FilterTabs
            label="Vendite o acquisti"
            tabs={[
              { href: tab(""), label: "Tutte", count: all.length, active: direction === "" },
              { href: tab("issued"), label: "Fatture di vendita", count: all.filter((d) => d.direction === "issued").length, active: direction === "issued" },
              { href: tab("received"), label: "Fatture di acquisto", count: all.filter((d) => d.direction === "received").length, active: direction === "received" },
            ]}
          />
        </div>
      )}
      {shown.length === 0 ? (
        <EmptyState title={direction ? `Nessuna fattura di ${direction === "issued" ? "vendita" : "acquisto"} da associare nel ${year}` : `Niente da associare nel ${year}`}>
          Tutte le fatture importate sono attribuite a un centro.
        </EmptyState>
      ) : (
        <div className={tableWrapClass}>
          <table className={tableClass}>
            <thead className={theadClass}>
              <tr>
                <th className={thClass}>Documento</th>
                <th className={thClass}>Righe</th>
                <th className={`${thClass} text-right`}>Imponibile</th>
                <th className={thClass}>Centro</th>
              </tr>
            </thead>
            <tbody>
              {docs.items.map((doc) => (
                <tr key={doc.id} className={trClass}>
                  <td className={tdClass}>
                    <Hint
                      align="left"
                      text={`${doc.direction === "issued" ? "Vendita" : "Acquisto"} n. ${doc.number ?? "—"} del ${formatDate(doc.document_date)}`}
                    >
                      <span className="font-semibold">{doc.counterparty ?? "—"}</span>
                    </Hint>
                  </td>
                  <td className={`${tdClass} max-w-xs text-sm text-neutral-600`}>
                    {/* A single line; the full text on hover. */}
                    <span className="block truncate" title={doc.lines.join(" · ")}>
                      {doc.lines[0] ?? "—"}
                    </span>
                  </td>
                  <td className={`m-show ${tdClass} text-right tabular-nums`}>{formatEuro(doc.amount_net)}</td>
                  <td className={tdClass}>
                    <AssignRow documentId={doc.id} centers={active} canRemember={doc.counterparty_id !== null} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Pager page={docs.page} pages={docs.pages} total={docs.total} size={docs.size} params={{ anno: String(year), righe: params.righe, tipo: direction }} />
      <ReviewSection year={year} lines={lines.items} total={lines.total} open={Boolean(params.righe)}>
        <Pager
          name="righe"
          page={lines.page}
          pages={lines.pages}
          total={lines.total}
          params={{ anno: String(year), pagina: params.pagina }}
        />
      </ReviewSection>
      <Rules rules={rules ?? []} parties={parties ?? []} centers={active} />
    </>
  );
}

// Rent lines attributed but not fully read (ADR-0025): without a sector,
// without a period, or split evenly across several centers.
function ReviewSection({
  year,
  lines,
  total,
  open,
  children,
}: {
  year: number;
  lines: ReviewLine[];
  total: number;
  open: boolean;
  children: ReactNode;
}) {
  if (lines.length === 0) return null;
  return (
    // Closed until needed: the document queue stays in the foreground.
    <details open={open} className="mt-8 rounded-2xl border border-line bg-white p-4 sm:p-5">
      <summary className="cursor-pointer text-lg font-semibold">Righe da controllare ({total})</summary>
      <p className="mb-4 text-sm text-neutral-500">
        Righe d&apos;affitto del {year} che il gestionale ha attribuito ma non ha letto del tutto. La merceologia si sceglie una volta per operatore nella pagina{" "}
        <Link href={`/merceologie?anno=${year}`} className="font-medium text-black underline underline-offset-4">
          Merceologie
        </Link>
        .
      </p>
      <div className={tableWrapClass}>
        <table className={tableClass}>
          <thead className={theadClass}>
            <tr>
              <th className={thClass}>Documento</th>
              <th className={thClass}>Riga</th>
              <th className={thClass}>Centri</th>
              <th className={thClass}>Cosa manca</th>
              <th className={`${thClass} text-right`}>Importo</th>
            </tr>
          </thead>
          <tbody>
            {lines.map((line) => (
              <tr key={line.line_id} className={trClass}>
                <td className={tdClass}>
                  <Hint align="left" text={`Fattura n. ${line.number ?? "—"} del ${formatDate(line.document_date)}`}>
                    <span className="font-semibold">{line.counterparty ?? "—"}</span>
                  </Hint>
                </td>
                <td className={`${tdClass} max-w-md text-sm text-neutral-600`}>
                  <span className="block truncate" title={line.description}>
                    {line.description}
                  </span>
                </td>
                <td className={tdClass}>{line.centers.join(", ") || "—"}</td>
                <td className={tdClass}>{line.problems.join(", ")}</td>
                <td className={`m-show ${tdClass} text-right tabular-nums`}>{formatEuro(line.amount)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {children}
    </details>
  );
}
