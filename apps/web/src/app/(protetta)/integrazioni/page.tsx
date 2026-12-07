import PageHeader from "@/components/page-header";
import { backendGet, requireUser } from "@/lib/session";
import type { FicStatus, YousignStatus } from "@/lib/types";
import { errorClass, successClass } from "@/lib/ui";

import FicPanel from "./fic-panel";
import YousignPanel from "./yousign-panel";

// Outcome of the return from Fatture in Cloud, read from the URL (?fic=...).
const FIC_OUTCOMES: Record<string, { ok: boolean; text: string }> = {
  collegato: { ok: true, text: "Fatture in Cloud collegato." },
  annullato: { ok: false, text: "Collegamento annullato su Fatture in Cloud." },
  errore: { ok: false, text: "Collegamento non riuscito: riprova. Il motivo è nel registro azioni." },
};

type Props = { searchParams: Promise<{ fic?: string }> };

export default async function IntegrationsPage({ searchParams }: Props) {
  await requireUser({ roles: ["admin"] });
  const { fic } = await searchParams;
  const outcome = fic ? FIC_OUTCOMES[fic] : undefined;
  const [status, yousign] = await Promise.all([
    backendGet<FicStatus>("/api/integrations/fic"),
    backendGet<YousignStatus>("/api/integrations/yousign"),
  ]);

  return (
    <>
      <PageHeader eyebrow="Amministrazione" title="Integrazioni" description="Collegamento con Fatture in Cloud e YouSign." />
      <div className="space-y-6">
        {outcome && <p className={outcome.ok ? successClass : errorClass}>{outcome.text}</p>}
        {status ? (
          <FicPanel status={status} />
        ) : (
          <p className={errorClass}>Impossibile leggere lo stato di Fatture in Cloud.</p>
        )}
        {yousign && <YousignPanel status={yousign} />}
      </div>
    </>
  );
}
