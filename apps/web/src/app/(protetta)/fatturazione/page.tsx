import EmptyState from "@/components/empty-state";
import { FilterTabs, SearchForm } from "@/components/filter-bar";
import Icon from "@/components/icons";
import ListPanel from "@/components/list-panel";
import PageHeader from "@/components/page-header";
import Pager from "@/components/pager";
import StatusBadge from "@/components/status-badge";
import SyncForm from "@/components/sync-form";
import YearSelect from "@/components/year-select";
import { formatDate, formatEuro } from "@/lib/format";
import { backendGet, requireUser } from "@/lib/session";
import type { DocumentPage, FicStatus } from "@/lib/types";

const PAGE_SIZE = 12;

// Document types as Fatture in Cloud calls them, translated.
const TYPE_LABELS: Record<string, string> = {
  invoice: "Fattura",
  credit_note: "Nota di credito",
  expense: "Spesa",
  passive_credit_note: "Nota di credito ricevuta",
};

type Props = {
  searchParams: Promise<{ anno?: string; tipo?: string; cerca?: string; pagina?: string }>;
};

// Invoicing as in the design prototype list (ADR-0023): year and import from
// Fatture in Cloud in the header; search, tabs (Tutti, Vendite, Acquisti),
// table and pages in a single panel.
export default async function InvoicingPage({ searchParams }: Props) {
  await requireUser({ roles: ["admin", "amministrazione"] });
  const params = await searchParams;
  const year = Number(params.anno) || new Date().getFullYear();
  const direction = params.tipo === "issued" || params.tipo === "received" ? params.tipo : "";
  const search = params.cerca?.slice(0, 100) ?? "";
  const page = Math.max(1, Number(params.pagina) || 1);

  // URLSearchParams builds the query string escaping the values: a search text
  // with "&" or "?" cannot alter the request to the backend.
  const query = new URLSearchParams({ year: String(year), limit: String(PAGE_SIZE), offset: String((page - 1) * PAGE_SIZE) });
  if (direction) query.set("direction", direction);
  if (search) query.set("search", search);
  // Tab counts with the same search: a single row for each.
  const count = (dir: string) => {
    const q = new URLSearchParams({ year: String(year), limit: "1" });
    if (dir) q.set("direction", dir);
    if (search) q.set("search", search);
    return backendGet<DocumentPage>(`/api/documents?${q}`);
  };
  const [status, result, all, issued, received] = await Promise.all([
    backendGet<FicStatus>("/api/integrations/fic"),
    backendGet<DocumentPage>(`/api/documents?${query}`),
    count(""),
    count("issued"),
    count("received"),
  ]);
  const pages = result ? Math.ceil(result.total_count / PAGE_SIZE) : 0;
  const tab = (value: string) => {
    const q = new URLSearchParams({ anno: String(year) });
    if (value) q.set("tipo", value);
    if (search) q.set("cerca", search);
    return `/fatturazione?${q}`;
  };
  const connected = Boolean(status?.connected && status.company_id);

  return (
    <div className="animate-in">
      <PageHeader
        eyebrow="Amministrazione"
        title="Fatturazione"
        description="Fatture emesse (vendite) e ricevute (acquisti), importate da Fatture in Cloud."
        actions={
          <>
            <YearSelect value={year} keep={{ tipo: direction, cerca: search }} />
            {connected && status && <SyncForm lastSync={status.last_sync} />}
          </>
        }
      />

      {!connected && (
        <div className="mb-5">
          <EmptyState title="Fatture in Cloud non è collegato">
            L&apos;admin può collegarlo dalla pagina Integrazioni. Dopo il collegamento, qui si importano le fatture di un anno.
          </EmptyState>
        </div>
      )}

      <ListPanel
        kicker="Documenti"
        title={`Fatture del ${year}`}
        search={<SearchForm value={search} placeholder="Cerca numero, cliente, fornitore…" keep={{ anno: String(year), tipo: direction }} />}
        tabs={
          <FilterTabs
            label="Tipo di documento"
            tabs={[
              { href: tab(""), label: "Tutte", count: all?.total_count, active: direction === "" },
              { href: tab("issued"), label: "Fatture di vendita", count: issued?.total_count, active: direction === "issued" },
              { href: tab("received"), label: "Fatture di acquisto", count: received?.total_count, active: direction === "received" },
            ]}
          />
        }
        empty={!result || result.total_count === 0 ? { title: "Nessun risultato", text: "Prova a modificare la ricerca o importa l'anno da Fatture in Cloud." } : undefined}
        footer={
          result && (
            <Pager inPanel noun="documenti" page={page} pages={pages} total={result.total_count} size={PAGE_SIZE} params={{ anno: String(year), tipo: direction, cerca: search }} />
          )
        }
      >
        {result && (
          <table className="data-table">
            <thead>
              <tr>
                <th>Documento</th>
                <th>Cliente / fornitore</th>
                <th>Data</th>
                <th>Tipologia</th>
                <th>Stato</th>
                <th className="text-right">Imponibile</th>
                <th className="text-right">Importo</th>
              </tr>
            </thead>
            <tbody>
              {result.documents.map((doc) => (
                <tr key={doc.id}>
                  <td>
                    <div className="flex items-center gap-3">
                      <div className="doc-icon">
                        <Icon name="fatture" size={15} />
                      </div>
                      <strong className="whitespace-nowrap">{doc.number ?? "—"}</strong>
                    </div>
                  </td>
                  <td className="max-w-[18rem]">
                    <strong className="block truncate" title={doc.counterparty ?? undefined}>
                      {doc.counterparty ?? "—"}
                    </strong>
                    {doc.description && (
                      <small className="truncate" title={doc.description}>
                        {doc.description}
                      </small>
                    )}
                  </td>
                  <td className="whitespace-nowrap">{formatDate(doc.document_date)}</td>
                  <td>{TYPE_LABELS[doc.doc_type] ?? doc.doc_type}</td>
                  <td>
                    <StatusBadge tone={doc.direction === "issued" ? "dark" : "muted"}>{doc.direction === "issued" ? "Vendita" : "Acquisto"}</StatusBadge>
                  </td>
                  <td className="text-right tabular-nums">{formatEuro(doc.amount_net)}</td>
                  <td className="m-show text-right font-semibold text-neutral-900 tabular-nums">{formatEuro(doc.amount_gross)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </ListPanel>
    </div>
  );
}
