"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { send } from "@/lib/api";

// Unlinks a device: its session ends right away. If it is the one in use, it is
// like logging out.
export default function UnlinkButton({ id, device, current }: { id: string; device: string; current: boolean }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function unlink() {
    const question = current
      ? "Scollegare questo dispositivo? Dovrai accedere di nuovo."
      : `Scollegare ${device}? Dovrà accedere di nuovo.`;
    if (!window.confirm(question)) return;
    setBusy(true);
    const result = await send("DELETE", `/api/auth/devices/${encodeURIComponent(id)}`);
    setBusy(false);
    if (!result.ok) {
      setError(result.message);
      return;
    }
    if (current) router.replace("/login");
    else router.refresh();
  }

  return (
    <>
      <button type="button" disabled={busy} onClick={unlink} className="secondary-button">
        {current ? "Esci da qui" : "Scollega"}
      </button>
      {error && <p className="text-xs text-bad-ink">{error}</p>}
    </>
  );
}
