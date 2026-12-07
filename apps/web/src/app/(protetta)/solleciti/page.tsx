import ListPanel from "@/components/list-panel";
import PageHeader from "@/components/page-header";
import Pager, { pageOf } from "@/components/pager";
import StatusBadge from "@/components/status-badge";
import { formatDate, formatDateTime, formatEuro } from "@/lib/format";
import { itemLabel } from "@/lib/open-items";
import { backendGet, requireUser } from "@/lib/session";
import type { DunningOverview, DunningSent, DunningTemplate } from "@/lib/types";

import AutoSettings from "./auto-settings";
import RemindButton from "./remind-button";
import Templates from "./templates";

type Props = { searchParams: Promise<{ pagina?: string; inviati?: string }> };

// Payment reminders (ADR-0011): invoices and proformas to collect that are
// overdue, even by a day. From here you email the operator with a template,
// switch on automatic sending, change the templates and see what has already
// gone out.
export default async function DunningPage({ searchParams }: Props) {
  await requireUser({ roles: ["admin", "amministrazione"] });
  const params = await searchParams;
  const [overview, templates, history] = await Promise.all([
    backendGet<DunningOverview>("/api/dunning"),
    backendGet<DunningTemplate[]>("/api/dunning/templates"),
    backendGet<DunningSent[]>("/api/dunning/history"),
  ]);
  const items = overview?.items ?? [];
  const configured = overview?.configured ?? false;
  const paged = pageOf(items, params.pagina);
  const sent = pageOf(history ?? [], params.inviati);
  const total = items.reduce((sum, item) => sum + Number(item.left), 0);
  // Operators without an email: the automatic reminder is not sent to them.
  const missing = Object.values(
    items
      .filter((item) => !item.email)
      .reduce<Record<string, { name: string; documents: number }>>((acc, item) => {
        acc[item.counterparty] ??= { name: item.counterparty, documents: 0 };
        acc[item.counterparty].documents += 1;
        return acc;
      }, {}),
  ).sort((a, b) => b.documents - a.documents || a.name.localeCompare(b.name));
  const today = new Date().toISOString().slice(0, 10);

  return (
    <div className="animate-in space-y-5">
      <PageHeader
        eyebrow="Contabilità"
        title="Solleciti"
        description="Fatture e proforma scaduti anche da un giorno: si manda l'email di sollecito all'operatore con un modello."
      />

      {!configured && (
        <div className="panel border-l-4 border-l-neutral-950 p-4 text-sm sm:p-5">
          <p className="font-semibold">Invio email non ancora attivo</p>
          <p className="mt-1 text-neutral-600">
            Intanto qui si vede cosa è scaduto. Il pulsante per mandare il sollecito si attiva appena il servizio di invio è pronto.
          </p>
        </div>
      )}

      {overview && (
        <AutoSettings
          auto={overview.auto}
          configured={configured}
          paused={overview.auto_paused}
          bankUpTo={overview.bank_up_to}
          scheduled={items.filter((item) => item.auto_next).length}
          missing={missing}
        />
      )}

      <ListPanel
        kicker={configured ? `Mittente: ${overview?.sender}` : "Da incassare"}
        title={`Scaduti · ${formatEuro(total)}`}
        empty={items.length === 0 ? { title: "Niente di scaduto", text: "Nessuna fattura o proforma da incassare oltre la scadenza." } : undefined}
        footer={<Pager inPanel noun="documenti" page={paged.page} pages={paged.pages} total={paged.total} params={{ inviati: params.inviati }} />}
      >
        <table className="data-table">
          <thead>
            <tr>
              <th>Operatore</th>
              <th>Scaduto da</th>
              <th>Email</th>
              <th>Solleciti</th>
              <th className="text-right">Resta</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {paged.items.map((item) => (
              <tr key={item.key}>
                <td className="max-w-xs">
                  <strong className="block truncate" title={item.counterparty}>
                    {item.counterparty}
                  </strong>
                  <small>
                    {itemLabel(item)} · {item.centers.join(", ") || "nessun centro"}
                  </small>
                </td>
                <td className="whitespace-nowrap">
                  <StatusBadge tone={item.overdue_days > 30 ? "dark" : "outline"}>
                    {item.overdue_days} {item.overdue_days === 1 ? "giorno" : "giorni"}
                  </StatusBadge>
                  <div className="mt-1 text-xs text-neutral-500">dal {formatDate(item.due_date ?? item.date)}</div>
                </td>
                <td className="max-w-[14rem]">
                  {item.email ? (
                    <span className="block truncate text-sm">{item.email}</span>
                  ) : (
                    <StatusBadge tone="outline">manca l&apos;email</StatusBadge>
                  )}
                </td>
                <td className="whitespace-nowrap text-sm">
                  {item.sent_count > 0 ? `${item.sent_count} · ultimo ${formatDate(item.last_sent!.slice(0, 10))}` : <span className="text-neutral-400">nessuno</span>}
                  {item.auto_next && (
                    <div className="mt-1 text-xs text-neutral-500">automatico {item.auto_next <= today ? "al prossimo giro delle 8" : `il ${formatDate(item.auto_next)}`}</div>
                  )}
                </td>
                <td className="m-show text-right font-semibold whitespace-nowrap tabular-nums">{formatEuro(item.left)}</td>
                <td className="text-right">
                  <RemindButton item={item} templates={templates ?? []} configured={configured} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </ListPanel>

      {/* grid-cols-1 is minmax(0, 1fr): on the phone the column stays as wide
          as the screen even with long subjects and emails, which are cut with
          "…" instead of pushing the boxes out. */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        <Templates templates={templates ?? []} />
        <ListPanel
          kicker="Storico"
          title="Solleciti mandati"
          empty={sent.total === 0 ? { title: "Nessun sollecito mandato", text: "Compaiono qui appena partono." } : undefined}
          footer={<Pager inPanel noun="solleciti" name="inviati" page={sent.page} pages={sent.pages} total={sent.total} params={{ pagina: params.pagina }} />}
        >
          <table className="data-table">
            <thead>
              <tr>
                <th>Documento</th>
                <th>A</th>
                <th>Quando</th>
              </tr>
            </thead>
            <tbody>
              {sent.items.map((row) => (
                <tr key={row.id}>
                  <td className="max-w-xs">
                    <strong className="block truncate" title={row.subject}>
                      {row.document_label}
                    </strong>
                    <small>{row.automatic ? "inviato in automatico" : (row.sent_by ?? "—")}</small>
                  </td>
                  <td className="max-w-[12rem]">
                    <span className="block truncate text-sm">{row.to_email}</span>
                  </td>
                  <td className="m-show whitespace-nowrap text-sm">{formatDateTime(row.sent_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </ListPanel>
      </div>
    </div>
  );
}
