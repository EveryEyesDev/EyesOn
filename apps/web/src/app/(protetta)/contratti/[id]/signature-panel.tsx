"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { send } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { SIGNATURE_LABELS, type ContractStatus, type Signature } from "@/lib/types";
import { buttonClass, cardClass, errorClass, inputClass, secondaryButtonClass } from "@/lib/ui";
import { useHydrated } from "@/lib/use-hydrated";

type Props = {
  contractId: number;
  contractStatus: ContractStatus;
  defaultEmail: string | null;
  signature: Signature | null;
  configured: boolean;
};

// Sending the contract for signature on YouSign and the status of the last
// request. The outcome arrives through the webhook: reloading the page is
// enough to see it.
export default function SignaturePanel({ contractId, contractStatus, defaultEmail, signature, configured }: Props) {
  const router = useRouter();
  const hydrated = useHydrated();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const email = String(form.get("signer_email") ?? "").trim();
    if (!window.confirm("Inviare il contratto alla firma? Da quel momento non si potrà più modificare.")) return;
    setBusy(true);
    setError("");
    const result = await send("POST", `/api/contracts/${contractId}/signature`, {
      signer_first_name: form.get("signer_first_name"),
      signer_last_name: form.get("signer_last_name"),
      signer_email: email || null,
    });
    setBusy(false);
    if (result.ok) router.refresh();
    else setError(result.message);
  }

  async function cancel() {
    if (!window.confirm("Annullare la richiesta di firma? Il contratto torna in bozza.")) return;
    setBusy(true);
    setError("");
    const result = await send("POST", `/api/contracts/${contractId}/signature/cancel`);
    setBusy(false);
    if (result.ok) router.refresh();
    else setError(result.message);
  }

  return (
    <section className={`${cardClass} mb-8 space-y-3`}>
      <h2 className="font-semibold">Firma elettronica</h2>
      {signature && (
        <p className="text-sm">
          {SIGNATURE_LABELS[signature.status]} · inviato a {signature.signer_email} il {formatDateTime(signature.sent_at)}
          {signature.completed_at && ` · chiuso il ${formatDateTime(signature.completed_at)}`}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        {signature?.has_signed_pdf && (
          <a href={`/api/contracts/${contractId}/signed-pdf`} className={secondaryButtonClass}>
            Scarica il contratto firmato
          </a>
        )}
        {signature?.status === "inviata" && (
          <button type="button" onClick={cancel} disabled={busy || !hydrated} className={secondaryButtonClass}>
            Annulla la richiesta di firma
          </button>
        )}
      </div>
      {contractStatus === "bozza" &&
        (configured ? (
          <form method="post" onSubmit={submit} className="grid gap-3 sm:grid-cols-4 sm:items-end">
            <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
              <span>Nome di chi firma</span>
              <input name="signer_first_name" required maxLength={100} className={inputClass} />
            </label>
            <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
              <span>Cognome</span>
              <input name="signer_last_name" required maxLength={100} className={inputClass} />
            </label>
            <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
              <span>Email</span>
              <input
                name="signer_email"
                type="email"
                maxLength={254}
                defaultValue={defaultEmail ?? ""}
                required={!defaultEmail}
                className={inputClass}
              />
            </label>
            <button type="submit" disabled={busy || !hydrated} className={buttonClass}>
              Invia alla firma
            </button>
          </form>
        ) : (
          <p className="text-sm text-neutral-500">
            YouSign non è ancora configurato: un amministratore deve inserire le chiavi (vedi Integrazioni).
          </p>
        ))}
      {error && <p className={errorClass}>{error}</p>}
    </section>
  );
}
