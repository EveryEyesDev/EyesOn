"use client";

import { useState } from "react";

import { send } from "@/lib/api";

// An on/off switch for a notification type (ADR-0012). It changes on screen
// right away and saves; if saving fails it goes back to how it was.
export default function PreferenceSwitch({ kind, label, enabled }: { kind: string; label: string; enabled: boolean }) {
  const [on, setOn] = useState(enabled);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function toggle() {
    const next = !on;
    setOn(next);
    setBusy(true);
    setError("");
    const result = await send("PUT", `/api/notifications/preferences/${kind}`, { enabled: next });
    setBusy(false);
    if (!result.ok) {
      setOn(!next);
      setError(result.message);
    }
  }

  return (
    <div className="flex flex-col items-end gap-1">
      <button
        type="button"
        role="switch"
        aria-checked={on}
        aria-label={label}
        disabled={busy}
        onClick={toggle}
        className={`relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition-colors ${on ? "bg-neutral-950" : "bg-neutral-200"}`}
      >
        <span
          className={`inline-block h-5 w-5 rounded-full bg-white shadow transition-transform ${on ? "translate-x-6" : "translate-x-1"}`}
          aria-hidden="true"
        />
      </button>
      {error && <p className="text-xs text-bad-ink">{error}</p>}
    </div>
  );
}
