import type { YousignStatus } from "@/lib/types";
import { cardClass } from "@/lib/ui";

// Read only: the YouSign keys live in the backend .env, never in the database
// or the browser (see docs/integrations.md). The page only shows the status:
// the technical instructions (.env variables, webhook address) live in the
// docs, not in front of the end user.
export default function YousignPanel({ status }: { status: YousignStatus }) {
  return (
    <section className={`${cardClass} space-y-2`}>
      <h2 className="font-semibold">YouSign</h2>
      {status.configured ? (
        <p className="text-sm">
          Configurato
          {status.sandbox
            ? " in modalità di prova (sandbox): i documenti inviati non hanno valore legale."
            : " in produzione: i documenti inviati sono firme reali."}
        </p>
      ) : (
        <p className="text-sm text-neutral-500">Non configurato.</p>
      )}
    </section>
  );
}
