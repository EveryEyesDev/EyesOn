"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { send } from "@/lib/api";
import type { Contract, Counterparty } from "@/lib/types";
import { errorClass, inputClass, secondaryButtonClass } from "@/lib/ui";

type Props = {
  contractId: number;
  clients: Counterparty[];
  currentId: number | null;
  // After saving (e.g. to reload the proforma preview).
  onLinked?: () => void;
};

// The Fatture in Cloud client the proformas are addressed to. It can be changed
// even on a signed contract: it is not in the signed text (ADR-0024).
export default function ClientPicker({ contractId, clients, currentId, onLinked }: Props) {
  const router = useRouter();
  const [chosen, setChosen] = useState(currentId ? String(currentId) : "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save() {
    setBusy(true);
    setError("");
    const result = await send<Contract>("PUT", `/api/contracts/${contractId}/client`, {
      client_id: chosen ? Number(chosen) : null,
    });
    setBusy(false);
    if (!result.ok) {
      setError(result.message);
      return;
    }
    router.refresh();
    onLinked?.();
  }

  if (clients.length === 0) {
    return (
      <p className="text-xs text-neutral-500">
        Nessun cliente importato da Fatture in Cloud: aggiorna i dati dalla pagina Integrazioni.
      </p>
    );
  }
  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-center gap-2">
        <select
          aria-label="Cliente su Fatture in Cloud"
          value={chosen}
          onChange={(event) => setChosen(event.target.value)}
          className={`${inputClass} min-w-0 flex-1 basis-56`}
        >
          <option value="">Non collegato</option>
          {clients.map((client) => (
            <option key={client.id} value={client.id}>
              {client.name}
              {client.vat_number ? ` · P.IVA ${client.vat_number}` : ""}
            </option>
          ))}
        </select>
        <button
          type="button"
          disabled={busy || chosen === (currentId ? String(currentId) : "")}
          onClick={save}
          className={secondaryButtonClass}
        >
          {chosen || !currentId ? "Collega" : "Scollega"}
        </button>
      </div>
      {error && <p className={errorClass}>{error}</p>}
    </div>
  );
}
