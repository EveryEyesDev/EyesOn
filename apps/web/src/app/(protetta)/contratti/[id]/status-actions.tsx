"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { send } from "@/lib/api";
import type { ContractStatus } from "@/lib/types";
import { errorClass, secondaryButtonClass } from "@/lib/ui";

export default function StatusActions({ id, status }: { id: number; status: ContractStatus }) {
  const router = useRouter();
  const [error, setError] = useState("");

  async function change(next: ContractStatus, question: string) {
    if (!window.confirm(question)) return;
    const result = await send("POST", `/api/contracts/${id}/status`, { status: next });
    if (result.ok) router.refresh();
    else setError(result.message);
  }

  return (
    <div className="space-y-2">
      {/* Out for signature: the only way out is cancelling the signature (panel above). */}
      {(status === "bozza" || status === "firmato") && (
        <button type="button" onClick={() => change("annullato", "Annullare il contratto?")} className={secondaryButtonClass}>
          Annulla contratto
        </button>
      )}
      {status === "annullato" && (
        <button type="button" onClick={() => change("bozza", "Riportare il contratto in bozza?")} className={secondaryButtonClass}>
          Riporta in bozza
        </button>
      )}
      {error && <p className={errorClass}>{error}</p>}
    </div>
  );
}
