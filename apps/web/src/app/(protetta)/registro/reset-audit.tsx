"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import PasswordConfirm from "@/components/password-confirm";
import { send } from "@/lib/api";
import { secondaryButtonClass } from "@/lib/ui";

// Empties the audit log (ADR-0020). One row is left saying who cleared it.
export default function ResetAudit() {
  const router = useRouter();
  const [open, setOpen] = useState(false);

  async function reset(password: string) {
    const result = await send("POST", "/api/audit/reset", { password });
    if (!result.ok) return result.message;
    router.refresh();
    return null;
  }

  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className={`${secondaryButtonClass} text-bad-ink! hover:border-bad-ink!`}>
        Azzera registro
      </button>
      {open && (
        <PasswordConfirm title="Azzerare il registro?" confirmLabel="Azzera il registro" onConfirm={reset} onClose={() => setOpen(false)}>
          <p>Tutte le righe del registro vengono cancellate definitivamente.</p>
          <p>Ne resta una sola: chi lo ha azzerato, quando, da quale indirizzo e quante righe c&apos;erano.</p>
        </PasswordConfirm>
      )}
    </>
  );
}
