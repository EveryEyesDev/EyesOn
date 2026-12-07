import PageHeader from "@/components/page-header";
import Pager, { pageOf } from "@/components/pager";
import { backendGet, requireUser } from "@/lib/session";
import { tableClass, tdClass, thClass, theadClass, trClass, tableWrapClass } from "@/lib/ui";
import type { AuditEntry } from "@/lib/types";

import ResetAudit from "./reset-audit";

// The action names saved by the backend (app/audit.py), translated for the
// reader.
const ACTION_LABELS: Record<string, string> = {
  login_failed: "Accesso non riuscito",
  password_ok: "Password corretta, in attesa del codice",
  login_ok: "Accesso",
  logout: "Uscita",
  account_locked: "Account bloccato per troppi tentativi",
  "2fa_enabled": "Verifica in due passaggi attivata",
  password_changed: "Password cambiata",
  user_created: "Utente creato",
  user_updated: "Utente modificato",
  password_reset: "Password reimpostata dall'admin",
  "2fa_reset": "Verifica in due passaggi reimpostata",
  user_deleted: "Utente cancellato",
  audit_reset: "Registro azzerato",
};

const dateFormat = new Intl.DateTimeFormat("it-IT", {
  dateStyle: "short",
  timeStyle: "medium",
  timeZone: "Europe/Rome",
});

export default async function AuditPage({ searchParams }: { searchParams: Promise<{ pagina?: string }> }) {
  await requireUser({ roles: ["admin"] });
  const entries = (await backendGet<AuditEntry[]>("/api/audit?limit=200")) ?? [];
  const shown = pageOf(entries, (await searchParams).pagina, 12);

  return (
    <section>
      <PageHeader eyebrow="Amministrazione" title="Registro azioni" description="Le ultime 200 azioni sensibili, dalla più recente." actions={<ResetAudit />} />
      <div className={tableWrapClass}>
        <table className={tableClass}>
          <thead className={theadClass}>
            <tr>
              <th className={thClass}>Quando</th>
              <th className={thClass}>Azione</th>
              <th className={thClass}>Utente</th>
              <th className={thClass}>Dettagli</th>
              <th className={thClass}>IP</th>
            </tr>
          </thead>
          <tbody>
            {shown.items.map((entry) => (
              <tr key={entry.id} className={trClass}>
                <td className={`${tdClass} whitespace-nowrap`}>
                  {dateFormat.format(new Date(entry.created_at))}
                </td>
                <td className={tdClass}>{ACTION_LABELS[entry.action] ?? entry.action}</td>
                <td className={tdClass}>{entry.user_email ?? "—"}</td>
                <td className={`${tdClass} max-w-xs font-mono text-sm`}>
                  <span className="block truncate" title={JSON.stringify(entry.details)}>
                    {Object.keys(entry.details).length > 0 ? JSON.stringify(entry.details) : ""}
                  </span>
                </td>
                <td className={tdClass}>{entry.ip ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Pager page={shown.page} pages={shown.pages} total={shown.total} size={shown.size} params={{}} />
    </section>
  );
}
