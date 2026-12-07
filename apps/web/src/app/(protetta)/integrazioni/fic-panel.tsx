"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import SyncForm from "@/components/sync-form";
import { send } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { FicStatus } from "@/lib/types";
import { buttonClass, cardClass, errorClass, inputClass, secondaryButtonClass } from "@/lib/ui";
import { useHydrated } from "@/lib/use-hydrated";

export default function FicPanel({ status }: { status: FicStatus }) {
  const router = useRouter();
  const hydrated = useHydrated();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function connect() {
    setBusy(true);
    setError("");
    const result = await send<{ authorization_url: string }>("POST", "/api/integrations/fic/connect");
    if (result.ok) {
      // Goes to the Fatture in Cloud page; on return FIC redirects here.
      window.location.assign(result.data.authorization_url);
      return;
    }
    setError(result.message);
    setBusy(false);
  }

  async function run(path: string, body?: unknown) {
    setBusy(true);
    setError("");
    const result = await send("POST", path, body);
    if (result.ok) router.refresh();
    else setError(result.message);
    setBusy(false);
  }

  return (
    <section className={`${cardClass} space-y-4`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-medium">Fatture in Cloud</h2>
        <span
          className={`rounded-full px-2 py-0.5 text-sm ${
            status.connected ? "bg-black text-white" : "bg-neutral-100 text-neutral-600"
          }`}
        >
          {status.connected ? "Collegato" : status.configured ? "Non collegato" : "Non configurato"}
        </span>
      </div>

      {!status.configured && (
        <p className="text-sm text-neutral-600">
          Mancano le credenziali dell&apos;app Fatture in Cloud. Vanno inserite nel file{" "}
          <code>services/core/.env</code> alle voci <code>FIC_CLIENT_ID</code> e{" "}
          <code>FIC_CLIENT_SECRET</code>, poi si riavvia il backend (vedi la guida).
        </p>
      )}

      {status.configured && !status.connected && (
        <div className="space-y-2">
          <p className="text-sm text-neutral-600">
            Collegando l&apos;account, il gestionale potrà leggere fatture, spese, clienti e
            fornitori, e creare i proforma. Non può modificare né cancellare le fatture.
          </p>
          <button type="button" onClick={connect} disabled={busy || !hydrated} className={buttonClass}>
            Collega Fatture in Cloud
          </button>
        </div>
      )}

      {status.connected && (
        <div className="space-y-4">
          <p className="text-sm">
            Azienda: <strong>{status.company_name ?? "da scegliere"}</strong>
            {status.connected_at && (
              <span className="text-neutral-500"> · collegato il {formatDateTime(status.connected_at)}</span>
            )}
          </p>

          {status.companies.length > 1 && (
            <label className="block max-w-sm flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
              <span>L&apos;account ha più aziende: scegli quella di EyesOn</span>
              <select
                value={status.company_id ?? ""}
                disabled={busy}
                onChange={(event) =>
                  run("/api/integrations/fic/company", { company_id: Number(event.target.value) })
                }
                className={inputClass}
              >
                <option value="" disabled>
                  Scegli…
                </option>
                {status.companies.map((company) => (
                  <option key={company.id} value={company.id}>
                    {company.name}
                  </option>
                ))}
              </select>
            </label>
          )}

          {status.company_id && <SyncForm lastSync={status.last_sync} />}

          <button
            type="button"
            disabled={busy}
            onClick={() => {
              if (window.confirm("Scollegare Fatture in Cloud? Le fatture già importate restano.")) {
                run("/api/integrations/fic/disconnect");
              }
            }}
            className={secondaryButtonClass}
          >
            Scollega
          </button>
        </div>
      )}

      {error && <p className={errorClass}>{error}</p>}
    </section>
  );
}
