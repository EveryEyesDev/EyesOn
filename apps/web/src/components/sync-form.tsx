"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { send } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { FicStatus, SyncRun } from "@/lib/types";
import { useHydrated } from "@/lib/use-hydrated";

import Dropdown, { yearOptions } from "./dropdown";
import Icon from "./icons";

const POLL_MS = 3000;

// Imports a year's invoices from Fatture in Cloud. Used on the Integrations
// page and in Invoicing.
//
// The sync runs in the background on the server (a whole year takes tens of
// seconds): the start answers right away, then this asks for the status every 3
// seconds until it is done.
export default function SyncForm({ lastSync }: { lastSync: SyncRun | null }) {
  const router = useRouter();
  const hydrated = useHydrated();
  const [run, setRun] = useState<SyncRun | null>(lastSync);
  const [error, setError] = useState("");
  const [year, setYear] = useState(String(lastSync?.year ?? new Date().getFullYear()));
  const running = run?.status === "running";

  useEffect(() => {
    if (!running) return;
    const timer = setInterval(async () => {
      const response = await fetch("/api/integrations/fic", { cache: "no-store" });
      if (!response.ok) return;
      const status = (await response.json()) as FicStatus;
      if (status.last_sync && status.last_sync.status !== "running") {
        setRun(status.last_sync);
        router.refresh();
      }
    }, POLL_MS);
    // When the page closes, the polling stops.
    return () => clearInterval(timer);
  }, [running, router]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const year = Number(new FormData(event.currentTarget).get("year"));
    setError("");
    const result = await send<SyncRun>("POST", "/api/integrations/fic/sync", { year });
    if (result.ok) setRun(result.data);
    else setError(result.message);
  }

  // In the Invoicing header, like the controls in the design prototype
  // (ADR-0023): "Importa 2026 ▾" and the button; below, how the last one went.
  return (
    <form method="post" onSubmit={submit} className="flex flex-col items-start gap-1.5 xl:items-end">
      <div className="flex flex-wrap items-center gap-2">
        <Dropdown
          label="Importa"
          name="year"
          value={year}
          options={yearOptions()}
          onChange={setYear}
          ariaLabel="Anno da importare da Fatture in Cloud"
          alignRight
        />
        <button type="submit" disabled={running || !hydrated} className="primary-button">
          <Icon name="proiezioni" size={15} />
          {running ? "Importazione in corso…" : "Sincronizza da FIC"}
        </button>
      </div>
      {run && (
        <p className={`text-[11px] ${run.status === "error" ? "text-bad-ink" : "text-neutral-400"}`}>
          {run.status === "running"
            ? `Importazione del ${run.year} in corso: può richiedere un minuto.`
            : run.status === "ok"
              ? `Ultima: ${run.year}, ${run.documents} documenti (${formatDateTime(run.started_at)})`
              : `Importazione del ${run.year} non riuscita: ${run.error ?? "errore sconosciuto"}`}
        </p>
      )}
      {error && <p className="text-[11px] text-bad-ink">{error}</p>}
    </form>
  );
}
