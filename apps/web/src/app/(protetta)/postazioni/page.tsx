import Link from "next/link";

import { Metric, compactEuro } from "@/components/charts";
import FixedToggle from "@/components/fixed-toggle";
import { FilterTabs, SearchForm } from "@/components/filter-bar";
import Hint from "@/components/hint";
import Icon from "@/components/icons";
import ListPanel from "@/components/list-panel";
import PageHeader from "@/components/page-header";
import Pager, { pageOf } from "@/components/pager";
import StatusBadge from "@/components/status-badge";
import YearSelect from "@/components/year-select";
import { formatDate, formatEuro } from "@/lib/format";
import { backendGet, requireUser } from "@/lib/session";
import { POSITION_LABELS, type Position, type PositionKind } from "@/lib/types";

type Props = { searchParams: Promise<{ anno?: string; tipo?: string; cerca?: string; pagina?: string }> };

const KINDS = Object.keys(POSITION_LABELS) as PositionKind[];

// Positions derived from the invoices (ADR-0025): who, in which center, with
// which brand, for how long. Fixed = contract of at least a year; temporary
// space = under a year; market = Christmas period. Layout from the design
// prototype (ADR-0023): numbers at the top, then the list in a single panel.
export default async function PositionsPage({ searchParams }: Props) {
  await requireUser({ roles: ["admin", "amministrazione"] });
  const params = await searchParams;
  const year = Number(params.anno) || new Date().getFullYear();
  const kind = KINDS.find((k) => k === params.tipo);
  // "Segnate a mano": the positions whose type was chosen by hand (ADR-0025).
  const manual = params.tipo === "a-mano";
  // All the positions of the year: the type is filtered here, so the tabs can
  // say how many there are per type.
  const positions = (await backendGet<Position[]>(`/api/positions?year=${year}`)) ?? [];
  const search = (params.cerca ?? "").trim().toLowerCase();
  const matching = positions.filter((p) =>
    !search ? true : [p.operator, p.center, p.brand ?? "", p.sector ?? ""].join(" ").toLowerCase().includes(search),
  );
  const found = manual ? matching.filter((p) => p.chosen) : kind ? matching.filter((p) => p.kind === kind) : matching;
  const tab = (value: string) => {
    const q = new URLSearchParams({ anno: String(year) });
    if (value) q.set("tipo", value);
    if (params.cerca) q.set("cerca", params.cerca);
    return `/postazioni?${q}`;
  };
  const shown = pageOf(found, params.pagina);
  const sum = (list: Position[]) => list.reduce((total, p) => total + Number(p.amount), 0);
  const ofKind = (k: PositionKind) => positions.filter((p) => p.kind === k);

  return (
    <div className="animate-in">
      <PageHeader
        eyebrow="Anagrafiche"
        title="Postazioni"
        description="Ricavate dalle fatture di vendita: un operatore in un centro, per il periodo fatturato senza interruzioni."
        actions={<YearSelect value={year} keep={{ tipo: kind, cerca: params.cerca }} />}
      />

      <section className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Metric dark label="Affitti fatturati" value={compactEuro(sum(positions))} pill={`${positions.length} post.`} hint={`Somma delle righe d'affitto del ${year}: ${formatEuro(sum(positions))}.`} />
        <Metric label="Postazioni fisse" value={String(ofKind("fisso").length)} pill={compactEuro(sum(ofKind("fisso")))} />
        <Metric label="Spazi temporanei" value={String(ofKind("temporaneo").length)} pill={`${ofKind("temporaneo").filter((p) => p.ongoing).length} in corso`} pillGood={false} />
        <Metric label="Mercatini di Natale" value={String(ofKind("natale").length)} pill={compactEuro(sum(ofKind("natale")))} />
      </section>

      <ListPanel
        kicker="Dalle fatture"
        title={`Postazioni del ${year}`}
        search={<SearchForm value={params.cerca} placeholder="Cerca operatore, centro, insegna…" keep={{ anno: String(year), tipo: manual ? "a-mano" : kind }} />}
        tabs={
          <FilterTabs
            label="Tipo di postazione"
            tabs={[
              { href: tab(""), label: "Tutte", count: matching.length, active: !kind && !manual },
              ...KINDS.map((k) => ({ href: tab(k), label: POSITION_LABELS[k], count: matching.filter((p) => p.kind === k).length, active: kind === k })),
              { href: tab("a-mano"), label: "Segnate a mano", count: matching.filter((p) => p.chosen).length, active: manual },
            ]}
          />
        }
        empty={
          found.length === 0
            ? {
                title: positions.length === 0 ? `Nessuna postazione nel ${year}` : "Nessun risultato",
                text: positions.length === 0 ? "Compaiono dopo aver importato le fatture e configurato i centri con le parole chiave." : "Prova a modificare la ricerca.",
              }
            : undefined
        }
        footer={<Pager inPanel noun="postazioni" page={shown.page} pages={shown.pages} total={shown.total} params={{ anno: String(year), tipo: manual ? "a-mano" : kind, cerca: params.cerca }} />}
      >
        <table className="data-table">
          <thead>
            <tr>
              <th>Operatore</th>
              <th>Centro</th>
              <th>Merceologia</th>
              <th>Tipo</th>
              <th>Periodo</th>
              <th className="text-right">Fatturato {year}</th>
            </tr>
          </thead>
          <tbody>
            {shown.items.map((p, index) => (
              <tr key={`${p.counterparty_id}-${p.center_id}-${p.brand}-${index}`}>
                <td className="max-w-[18rem]">
                  <strong className="block truncate" title={p.operator}>
                    {p.operator}
                  </strong>
                  {p.brand && <small>{p.brand}</small>}
                </td>
                <td>
                  <strong>{p.center}</strong>
                </td>
                <td>
                  {p.sector ?? (
                    <Link href={`/merceologie?anno=${year}`} className="text-neutral-400 underline underline-offset-4">
                      da scegliere
                    </Link>
                  )}
                </td>
                <td>
                  {/* Fixed and temporary: only the Fixed/Temporary choice,
                      which already tells the type (ADR-0025). Markets stay
                      automatic. */}
                  {p.kind === "natale" ? (
                    <StatusBadge tone="muted">{POSITION_LABELS[p.kind]}</StatusBadge>
                  ) : (
                    <FixedToggle position={p} />
                  )}
                  {p.ongoing && p.kind === "temporaneo" && (
                    <Hint text="Ancora in corso: se continua fino a un anno diventa una postazione fissa.">
                      <span className="mt-1 block text-xs text-neutral-500">in corso</span>
                    </Hint>
                  )}
                </td>
                <td className="whitespace-nowrap">
                  {p.start && p.end ? (
                    <Hint text={`${p.days} giorni fatturati senza interruzioni`}>
                      <span className="flex items-center gap-2">
                        <Icon name="calendario" size={14} />
                        {formatDate(p.start)} – {formatDate(p.end)}
                      </span>
                    </Hint>
                  ) : (
                    <span className="text-neutral-400">senza date</span>
                  )}
                </td>
                <td className="m-show text-right font-semibold text-neutral-900 tabular-nums">{formatEuro(p.amount)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </ListPanel>
    </div>
  );
}
