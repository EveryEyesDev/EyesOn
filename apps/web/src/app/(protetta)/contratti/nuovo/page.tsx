import PageHeader from "@/components/page-header";
import { backendGet, requireUser } from "@/lib/session";
import type { Center, ContractTemplate, Counterparty } from "@/lib/types";

import ContractForm from "../contract-form";

export default async function NewContractPage() {
  await requireUser({ roles: ["admin", "amministrazione"] });
  const [centers, clients, templates] = await Promise.all([
    backendGet<Center[]>("/api/centers"),
    backendGet<Counterparty[]>("/api/counterparties?supplier=false"),
    backendGet<ContractTemplate[]>("/api/contract-templates"),
  ]);
  return (
    <>
      <PageHeader eyebrow="Contratti" title="Nuovo contratto" />
      <ContractForm
        centers={(centers ?? []).filter((center) => center.is_active)}
        clients={clients ?? []}
        templates={templates ?? []}
      />
    </>
  );
}
