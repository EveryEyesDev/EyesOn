"use client";

import { useEffect, useState } from "react";

import Icon from "@/components/icons";
import { send } from "@/lib/api";
import { currentSubscription, pushSupported, subscribe, unsubscribe, type PushConfig } from "@/lib/push";

type State = "loading" | "unconfigured" | "unsupported" | "off" | "on";

// Notifications on THIS device (ADR-0012): each phone or computer is enabled
// once, with the browser's permission. The choices on what to receive (below,
// on the page) apply to every device.
export default function DeviceNotifications() {
  const [state, setState] = useState<State>("loading");
  const [publicKey, setPublicKey] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      const response = await fetch("/api/notifications/config", { cache: "no-store" });
      const config = response.ok ? ((await response.json()) as PushConfig) : null;
      let next: State;
      if (!config?.configured || !config.public_key) next = "unconfigured";
      else if (!pushSupported()) next = "unsupported";
      else next = (await currentSubscription()) ? "on" : "off";
      if (cancelled) return;
      setPublicKey(config?.public_key ?? "");
      setState(next);
    }
    load().catch(() => !cancelled && setState("unconfigured"));
    return () => {
      cancelled = true;
    };
  }, []);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setMessage("");
    try {
      await action();
    } catch (error) {
      const reason = error instanceof DOMException ? ` (${error.name})` : "";
      setMessage(`Operazione non riuscita su questo browser${reason}.`);
    }
    setBusy(false);
  }

  if (state === "loading") return <p className="text-sm text-neutral-400">Controllo in corso…</p>;
  if (state === "unconfigured") {
    return <p className="text-sm text-neutral-500">Le notifiche non sono ancora attive sul server.</p>;
  }
  if (state === "unsupported") {
    return (
      <p className="text-sm text-neutral-500">
        Questo browser non riceve notifiche. Su iPhone installa il gestionale con Condividi → Aggiungi alla schermata
        Home e aprilo da lì.
      </p>
    );
  }

  return (
    <div className="space-y-3">
      <p className="flex items-center gap-2 text-sm">
        <span className={`h-2.5 w-2.5 rounded-full ${state === "on" ? "bg-good" : "bg-neutral-300"}`} aria-hidden="true" />
        {state === "on" ? "Attive su questo dispositivo" : "Spente su questo dispositivo"}
      </p>
      <div className="flex flex-wrap gap-2">
        {state === "off" ? (
          <button
            type="button"
            disabled={busy}
            className="primary-button"
            onClick={() =>
              run(async () => {
                const error = await subscribe(publicKey);
                if (error) setMessage(error);
                else setState("on");
              })
            }
          >
            <Icon name="campanella" size={15} />
            Attiva su questo dispositivo
          </button>
        ) : (
          <>
            <button
              type="button"
              disabled={busy}
              className="primary-button"
              onClick={() =>
                run(async () => {
                  const result = await send("POST", "/api/notifications/test");
                  setMessage(result.ok ? "Notifica di prova inviata." : result.message);
                })
              }
            >
              Manda una prova
            </button>
            <button
              type="button"
              disabled={busy}
              className="secondary-button"
              onClick={() =>
                run(async () => {
                  await unsubscribe();
                  setState("off");
                })
              }
            >
              Spegni su questo dispositivo
            </button>
          </>
        )}
      </div>
      {message && <p className="text-xs text-neutral-500">{message}</p>}
    </div>
  );
}
