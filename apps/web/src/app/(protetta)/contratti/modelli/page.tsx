import PageHeader from "@/components/page-header";
import { backendGet, requireUser } from "@/lib/session";
import type { ContractTemplate, Placeholder } from "@/lib/types";
import { cardClass } from "@/lib/ui";

import TemplateEditor from "./template-editor";

export default async function TemplatesPage() {
  await requireUser({ roles: ["admin", "amministrazione"] });
  const [templates, placeholders] = await Promise.all([
    backendGet<ContractTemplate[]>("/api/contract-templates"),
    backendGet<Placeholder[]>("/api/contract-templates/placeholders"),
  ]);

  return (
    <>
      <PageHeader
        eyebrow="Contratti"
        title="Modelli di contratto"
        description="Il testo da cui il gestionale genera il PDF del contratto, da far firmare all'operatore."
      />
      <section className={`${cardClass} mb-6`}>
        <h2 className="mb-2 font-medium">Segnaposto disponibili</h2>
        <p className="mb-3 text-sm text-muted">
          Scrivili tra parentesi quadre, come [Operatore], oppure inseriscili con i pulsanti sotto il testo: nel
          PDF vengono sostituiti con i dati del contratto. Uno scritto male resta com&apos;è, così si nota subito.
        </p>
        <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
          {(placeholders ?? []).map((placeholder) => (
            <div key={placeholder.key} className="flex items-center gap-2">
              <dt className="rounded-md bg-ground px-2 py-0.5 font-semibold">[{placeholder.label}]</dt>
              <dd className="text-muted">{placeholder.description}</dd>
            </div>
          ))}
        </dl>
      </section>
      <div className="space-y-6">
        {(templates ?? []).map((template) => (
          <TemplateEditor key={template.id} template={template} placeholders={placeholders ?? []} />
        ))}
        <div>
          <h2 className="mb-3 font-medium">Nuovo modello</h2>
          <TemplateEditor placeholders={placeholders ?? []} />
        </div>
      </div>
    </>
  );
}
