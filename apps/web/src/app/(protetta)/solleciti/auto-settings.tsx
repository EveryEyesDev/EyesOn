"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { send } from "@/lib/api";
import { formatDate } from "@/lib/format";
import type { DunningAuto } from "@/lib/types";
import { inputClass } from "@/lib/ui";

type Missing = { name: string; documents: number };

// Automatic dunning (ADR-0011): the switch, the days and the warnings. Every
// morning at 8 the server sends the first reminder after N days late and the
// second M days after the first, only to those with an email. Those without one
// are listed here: nothing is sent to them.
export default function AutoSettings({
  auto,
  configured,
  paused,
  bankUpTo,
  scheduled,
  missing,
}: {
  auto: DunningAuto;
  configured: boolean;
  paused: string | null;
  bankUpTo: string | null;
  // How many documents will get the next reminder automatically.
  scheduled: number;
  missing: Missing[];
}) {
  const router = useRouter();
  const [on, setOn] = useState(auto.auto_enabled);
  const [first, setFirst] = useState(String(auto.first_after_days));
  const [repeat, setRepeat] = useState(String(auto.repeat_after_days));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const changed = first !== String(auto.first_after_days) || repeat !== String(auto.repeat_after_days);

  async function save(enabled: boolean) {
    const firstDays = Number(first);
    const repeatDays = Number(repeat);
    if (![firstDays, repeatDays].every((n) => Number.isInteger(n) && n >= 1 && n <= 90)) {
      setError("I giorni vanno da 1 a 90.");
      return false;
    }
    setBusy(true);
    setError("");
    const result = await send("PUT", "/api/dunning/settings", {
      auto_enabled: enabled,
      first_after_days: firstDays,
      repeat_after_days: repeatDays,
    });
    setBusy(false);
    if (!result.ok) {
      setError(result.message);
      return false;
    }
    router.refresh();
    return true;
  }

  async function toggle() {
    const next = !on;
    setOn(next);
    if (!(await save(next))) setOn(!next);
  }

  const shown = missing.slice(0, 6);
  const others = missing.length - shown.length;

  return (
    <section className="panel p-4 sm:p-5" aria-label="Invio automatico dei solleciti">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="section-kicker">Invio automatico</p>
          <h2 className="section-title">Solleciti in automatico</h2>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={on}
          aria-label="Invio automatico dei solleciti"
          disabled={busy || !configured}
          onClick={toggle}
          className={`relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition-colors disabled:opacity-40 ${on ? "bg-neutral-950" : "bg-neutral-200"}`}
        >
          <span className={`inline-block h-5 w-5 rounded-full bg-white shadow transition-transform ${on ? "translate-x-6" : "translate-x-1"}`} aria-hidden="true" />
        </button>
      </div>

      <div className="mt-4 grid gap-2 sm:grid-cols-2">
        <label className="flex items-center justify-between gap-3 rounded-lg border border-neutral-200 px-3 py-2">
          <span className="min-w-0 text-sm">
            <span className="block font-semibold">Primo sollecito</span>
            <span className="block text-xs text-neutral-500">giorni di ritardo</span>
          </span>
          <input
            type="number"
            inputMode="numeric"
            min={1}
            max={90}
            value={first}
            onChange={(event) => setFirst(event.target.value)}
            className={`${inputClass} h-9! w-16! shrink-0 text-center`}
          />
        </label>
        <label className="flex items-center justify-between gap-3 rounded-lg border border-neutral-200 px-3 py-2">
          <span className="min-w-0 text-sm">
            <span className="block font-semibold">Secondo sollecito</span>
            <span className="block text-xs text-neutral-500">giorni dopo il primo</span>
          </span>
          <input
            type="number"
            inputMode="numeric"
            min={1}
            max={90}
            value={repeat}
            onChange={(event) => setRepeat(event.target.value)}
            className={`${inputClass} h-9! w-16! shrink-0 text-center`}
          />
        </label>
      </div>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-neutral-500">Ogni mattina alle 8, solo a chi ha un&apos;email. Mai più di due: poi solo a mano.</p>
        {changed && (
          <button type="button" disabled={busy} onClick={() => save(on)} className="primary-button h-9!">
            Salva i giorni
          </button>
        )}
      </div>

      {error && <p className="mt-2 text-xs text-bad-ink">{error}</p>}

      {!configured ? (
        <p className="mt-3 text-xs text-neutral-500">Si può accendere appena il servizio di invio email è attivo sul server.</p>
      ) : on && paused ? (
        <div className="mt-4 border-l-4 border-l-neutral-950 bg-neutral-50 px-3 py-2.5 text-sm">
          <p className="font-semibold">In pausa</p>
          <p className="mt-0.5 text-neutral-600">Non parte nessun sollecito automatico: {paused}.</p>
        </div>
      ) : on ? (
        <p className="mt-3 text-xs text-neutral-500">
          Attivo{bankUpTo ? ` · estratto conto fino al ${formatDate(bankUpTo)}` : ""} · {scheduled}{" "}
          {scheduled === 1 ? "documento riceverà" : "documenti riceveranno"} il prossimo sollecito in automatico.
        </p>
      ) : (
        <p className="mt-3 text-xs text-neutral-500">Spento: i solleciti partono solo con il pulsante «Sollecita».</p>
      )}

      {missing.length > 0 && (
        <div className="mt-4 border-l-4 border-l-bad-ink bg-bad/5 px-3 py-2.5 text-sm" role="note">
          <p className="font-semibold">
            Mancano le email di {missing.length} {missing.length === 1 ? "operatore" : "operatori"}
          </p>
          <p className="mt-0.5 text-neutral-700">
            Senza email il sollecito automatico non può essere inviato. Scrivetela una volta con «Sollecita»: resta ricordata per i
            prossimi.
          </p>
          <p className="mt-1.5 text-neutral-700">
            {shown.map((m) => `${m.name}${m.documents > 1 ? ` (${m.documents})` : ""}`).join(", ")}
            {others > 0 && ` e altri ${others}`}.
          </p>
        </div>
      )}
    </section>
  );
}
