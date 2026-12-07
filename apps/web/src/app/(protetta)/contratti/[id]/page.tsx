import { notFound } from "next/navigation";

import ClientPicker from "@/components/client-picker";
import PageHeader from "@/components/page-header";
import { formatDate, formatEuro } from "@/lib/format";
import { backendGet, requireUser } from "@/lib/session";
import {
  KIND_LABELS,
  STATUS_LABELS,
  type Center,
  type Contract,
  type ContractTemplate,
  type Counterparty,
  type Signature,
  type YousignStatus,
} from "@/lib/types";
import { cardClass, secondaryButtonClass, tableClass, tdClass, thClass, theadClass, trClass, tableWrapClass } from "@/lib/ui";

import ContractForm from "../contract-form";
import GenerateProforma from "./generate-proforma";
import SignaturePanel from "./signature-panel";
import StatusActions from "./status-actions";

type Props = { params: Promise<{ id: string }> };

export default async function ContractPage({ params }: Props) {
  await requireUser({ roles: ["admin", "amministrazione"] });
  const { id } = await params;
  // Numbers only: a crafted id does not even reach the backend.
  if (!/^\d+$/.test(id)) notFound();
  const contract = await backendGet<Contract>(`/api/contracts/${id}`);
  if (!contract) notFound();

  const editable = contract.status === "bozza" || contract.status === "annullato";
  const [centers, clients, templates] = await Promise.all([
    editable ? backendGet<Center[]>("/api/centers") : null,
    // Clients are always needed: on a signed contract only the client can be
    // linked (ADR-0024).
    backendGet<Counterparty[]>("/api/counterparties?supplier=false"),
    editable ? backendGet<ContractTemplate[]>("/api/contract-templates") : null,
  ]);
  const [signature, yousign] = await Promise.all([
    backendGet<Signature | null>(`/api/contracts/${contract.id}/signature`),
    backendGet<YousignStatus>("/api/integrations/yousign"),
  ]);

  const figures = [
    ["Costo verso il centro", contract.totals.cost],
    ["Vendita all'operatore", contract.totals.sale],
    ["Utile", contract.totals.margin],
    ["di cui extra Natale", contract.totals.christmas_extra],
  ] as const;

  return (
    <>
      <PageHeader
        eyebrow="Contratto"
        title={contract.operator_name}
        description={`${contract.shopping_center} · ${KIND_LABELS[contract.kind]} · ${formatDate(contract.start_date)} – ${formatDate(contract.end_date)} · ${STATUS_LABELS[contract.status]}`}
        actions={
          <a href={`/api/contracts/${contract.id}/pdf`} className={secondaryButtonClass}>
            Scarica PDF
          </a>
        }
      />
      <div className="mb-6 grid gap-3 sm:grid-cols-4">
        {figures.map(([label, value]) => (
          <div key={label} className={cardClass}>
            <p className="text-sm uppercase tracking-wide text-neutral-500">{label}</p>
            <p className="mt-1 text-lg font-semibold tabular-nums">{formatEuro(value)}</p>
          </div>
        ))}
      </div>
      <div className={`mb-8 ${tableWrapClass}`}>
        <table className={tableClass}>
          <thead className={theadClass}>
            <tr>
              <th className={thClass}>Periodo</th>
              <th className={thClass}>Settimane</th>
              <th className={thClass}>Prezzo</th>
              <th className={`${thClass} text-right`}>Acquisto</th>
              <th className={`${thClass} text-right`}>Vendita</th>
            </tr>
          </thead>
          <tbody>
            {contract.periods.map((period) => (
              <tr key={period.id} className={trClass}>
                <td className={tdClass}>
                  {period.label}
                  {period.is_christmas && <span className="ml-2 text-sm text-neutral-500">Natale</span>}
                </td>
                <td className={tdClass}>{Number(period.weeks)}</td>
                <td className={tdClass}>{period.pricing === "a_corpo" ? "A corpo" : "A settimana"}</td>
                <td className={`${tdClass} text-right tabular-nums`}>{formatEuro(period.purchase_price)}</td>
                <td className={`${tdClass} text-right tabular-nums`}>{formatEuro(period.sale_price)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {contract.status !== "annullato" && (
        <SignaturePanel
          contractId={contract.id}
          contractStatus={contract.status}
          defaultEmail={contract.operator_email}
          signature={signature}
          configured={yousign?.configured ?? false}
        />
      )}
      <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
        <StatusActions id={contract.id} status={contract.status} />
        {contract.status !== "annullato" && <GenerateProforma contractId={contract.id} />}
      </div>
      {editable ? (
        <>
          <h2 className="mb-4 text-lg font-semibold">Modifica</h2>
          <ContractForm contract={contract} centers={centers ?? []} clients={clients ?? []} templates={templates ?? []} />
        </>
      ) : (
        <>
          <section className={`${cardClass} mb-6 space-y-3`}>
            <div>
              <h2 className="font-medium">Cliente su Fatture in Cloud</h2>
              <p className="text-sm text-neutral-500">
                {contract.client_name
                  ? `Collegato: ${contract.client_name}. I proforma vengono intestati a questo cliente.`
                  : "Non collegato: serve per emettere i proforma su Fatture in Cloud. Si può collegare anche a contratto firmato."}
              </p>
            </div>
            <ClientPicker contractId={contract.id} clients={clients ?? []} currentId={contract.client_id} />
          </section>
          <p className="text-sm text-neutral-500">
          Il contratto è in firma o firmato: non si può modificare. Per cambiarlo annulla prima la firma in corso, oppure annulla il contratto e creane uno nuovo.
          </p>
        </>
      )}
    </>
  );
}
