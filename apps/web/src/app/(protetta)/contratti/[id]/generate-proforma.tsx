"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { send } from "@/lib/api";
import { buttonClass, errorClass, inputClass } from "@/lib/ui";
import { useHydrated } from "@/lib/use-hydrated";

// Creates draft proformas from the contract: they stay in the app until someone
// issues them on Fatture in Cloud from the Proforma page.
export default function GenerateProforma({ contractId }: { contractId: number }) {
  const router = useRouter();
  const hydrated = useHydrated();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const split = new FormData(event.currentTarget).get("split");
    setBusy(true);
    setError("");
    const result = await send("POST", `/api/contracts/${contractId}/proforma`, { split });
    setBusy(false);
    if (result.ok) router.push("/proforma");
    else setError(result.message);
  }

  return (
    <form method="post" onSubmit={submit} className="flex flex-wrap items-end gap-2">
      <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
        <span>Proforma</span>
        <select name="split" defaultValue="unico" className={inputClass}>
          <option value="unico">Uno per tutto il contratto</option>
          <option value="per_periodo">Uno per ogni periodo</option>
        </select>
      </label>
      <button type="submit" disabled={busy || !hydrated} className={buttonClass}>
        Genera proforma
      </button>
      {error && <p className={errorClass}>{error}</p>}
    </form>
  );
}
