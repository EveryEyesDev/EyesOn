"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { send } from "@/lib/api";
import type { Center } from "@/lib/types";
import { buttonClass, errorClass, inputClass } from "@/lib/ui";
import { useHydrated } from "@/lib/use-hydrated";

// Assigns a document to a center, or to overheads (accountant, software,
// certified email: they belong to no center, ADR-0007). With "remember" the
// choice becomes a rule for that client/supplier: its future documents are
// assigned on their own.
const GENERAL = "generali";

export default function AssignRow({ documentId, centers, canRemember }: {
  documentId: number;
  centers: Center[];
  canRemember: boolean;
}) {
  const router = useRouter();
  const hydrated = useHydrated();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    const result = await send("POST", "/api/attribution/assign", {
      document_id: documentId,
      shopping_center_id: form.get("center") === GENERAL ? null : Number(form.get("center")),
      remember: form.get("remember") === "on",
    });
    if (result.ok) router.refresh();
    else setError(result.message);
    setBusy(false);
  }

  return (
    <form method="post" onSubmit={submit} className="flex flex-wrap items-center gap-2">
      <select name="center" required defaultValue="" aria-label="Centro commerciale" className={`${inputClass} w-48`}>
        <option value="" disabled>
          Centro…
        </option>
        <option value={GENERAL}>Spese generali (nessun centro)</option>
        {centers.map((center) => (
          <option key={center.id} value={center.id}>
            {center.name}
          </option>
        ))}
      </select>
      {canRemember && (
        <label className="flex items-center gap-1 text-sm">
          {/* Unchecked by default: many operators work in several centers, and
              for them the right way is the centers' keywords. */}
          <input name="remember" type="checkbox" />
          Sempre per questa controparte
        </label>
      )}
      <button type="submit" disabled={busy || !hydrated} className={buttonClass}>
        Associa
      </button>
      {error && <p className={errorClass}>{error}</p>}
    </form>
  );
}
