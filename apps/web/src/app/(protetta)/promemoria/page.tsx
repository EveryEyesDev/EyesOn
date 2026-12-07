import Link from "next/link";

import { FilterTabs } from "@/components/filter-bar";
import Icon from "@/components/icons";
import PageHeader from "@/components/page-header";
import { todayIso } from "@/lib/period";
import { KIND_LABELS, WEEKDAYS, dayTitle, monthGrid, monthTitle, shiftMonth, shortTime } from "@/lib/reminders";
import { backendGet, requireUser } from "@/lib/session";
import type { CalendarEvent, Person, Reminder } from "@/lib/types";

import TodoList, { NewReminder } from "./todo-list";

type Props = { searchParams: Promise<{ mese?: string; giorno?: string; vista?: string }> };

const MONTH = /^\d{4}-(0[1-9]|1[0-2])$/;
const DAY = /^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/;

// Reminders (ADR-0026): the month calendar with the deadlines the system knows
// (spots, contracts, proformas, fixed costs) and the staff reminders; below,
// the to-do list. Everything is chosen from the URL
// (?mese=2026-11&giorno=2026-11-19): days are links, no script.
export default async function RemindersPage({ searchParams }: Props) {
  await requireUser();
  const params = await searchParams;
  const today = todayIso();
  const month = params.mese && MONTH.test(params.mese) ? params.mese : today.slice(0, 7);
  const selected =
    params.giorno && DAY.test(params.giorno) && params.giorno.startsWith(month)
      ? params.giorno
      : today.startsWith(month)
        ? today
        : `${month}-01`;
  const done = params.vista === "fatti";
  const grid = monthGrid(month);

  const [events, reminders, people, open] = await Promise.all([
    backendGet<CalendarEvent[]>(`/api/calendar?start=${grid[0]}&end=${grid[grid.length - 1]}`),
    backendGet<Reminder[]>(`/api/reminders?state=${done ? "fatti" : "aperti"}`),
    backendGet<Person[]>("/api/reminders/people"),
    // The number on the "Da fare" tab even while looking at the done ones.
    done ? backendGet<Reminder[]>("/api/reminders?state=aperti") : Promise.resolve(null),
  ]);
  const byDay = new Map<string, CalendarEvent[]>();
  for (const event of events ?? []) byDay.set(event.date, [...(byDay.get(event.date) ?? []), event]);
  const dayEvents = byDay.get(selected) ?? [];
  const href = (q: { mese?: string; giorno?: string; vista?: string }) => {
    const query = new URLSearchParams();
    const next = { mese: month, giorno: selected, vista: done ? "fatti" : undefined, ...q };
    for (const [key, value] of Object.entries(next)) if (value) query.set(key, value);
    return `/promemoria?${query}`;
  };
  const openCount = (done ? open : reminders)?.length;

  return (
    <div className="animate-in flex flex-col gap-5">
      <PageHeader
        eyebrow="Organizzazione"
        title="Promemoria"
        description="Il calendario con le scadenze del gestionale e i promemoria dello staff, e le cose da fare."
        actions={<NewReminder people={people ?? []} />}
      />

      <section className="grid gap-5 xl:grid-cols-[1.6fr_1fr]">
        <div className="panel min-w-0 p-4 sm:p-6">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="section-kicker">Calendario</p>
              <h2 className="section-title capitalize">{monthTitle(month)}</h2>
            </div>
            <nav aria-label="Mesi" className="flex items-center gap-1.5">
              <Link href={href({ mese: shiftMonth(month, -1), giorno: undefined })} className="icon-button border border-neutral-200 bg-white" aria-label="Mese prima">
                <Icon name="destra" size={16} className="rotate-180" />
              </Link>
              <Link href={href({ mese: today.slice(0, 7), giorno: today })} className="secondary-button">
                Oggi
              </Link>
              <Link href={href({ mese: shiftMonth(month, 1), giorno: undefined })} className="icon-button border border-neutral-200 bg-white" aria-label="Mese dopo">
                <Icon name="destra" size={16} />
              </Link>
            </nav>
          </div>

          <div className="grid grid-cols-7 gap-1 text-center text-[10px] font-semibold tracking-[.12em] text-neutral-400 uppercase sm:gap-1.5">
            {WEEKDAYS.map((day) => (
              <span key={day} className="py-1">
                {day}
              </span>
            ))}
          </div>
          <div className="grid grid-cols-7 gap-1 sm:gap-1.5">
            {grid.map((day) => {
              const list = byDay.get(day) ?? [];
              const inMonth = day.startsWith(month);
              const isSelected = day === selected;
              const important = list.some((e) => e.important && !e.done);
              return (
                <Link
                  key={day}
                  href={href({ mese: day.slice(0, 7), giorno: day })}
                  aria-current={isSelected ? "date" : undefined}
                  aria-label={`${dayTitle(day)}: ${list.length === 0 ? "nessun evento" : list.length === 1 ? "1 evento" : `${list.length} eventi`}`}
                  className={`flex min-h-12 min-w-0 flex-col rounded-lg border p-1 text-left transition-colors sm:min-h-24 sm:p-1.5 ${
                    isSelected
                      ? "border-neutral-950 bg-neutral-950 text-white"
                      : `${inMonth ? "border-neutral-200/80 bg-white" : "border-transparent bg-neutral-50 text-neutral-300"} hover:border-neutral-400`
                  }`}
                >
                  <span
                    className={`flex h-6 w-6 items-center justify-center rounded-md text-xs font-semibold tabular-nums ${
                      day === today && !isSelected ? "bg-neutral-950 text-white" : ""
                    }`}
                  >
                    {Number(day.slice(8))}
                  </span>
                  {/* On the phone one dot per event (at most 3), from tablet up the titles. */}
                  {list.length > 0 && (
                    <span className="mt-auto flex gap-0.5 px-0.5 pb-0.5 sm:hidden">
                      {list.slice(0, 3).map((event, i) => (
                        <span
                          key={i}
                          className={`h-1.5 w-1.5 rounded-full ${isSelected ? "bg-white" : event.important && !event.done ? "bg-bad-ink" : "bg-neutral-400"}`}
                        />
                      ))}
                    </span>
                  )}
                  <span className="mt-1 hidden min-w-0 flex-col gap-0.5 sm:flex">
                    {list.slice(0, 2).map((event, i) => (
                      <span
                        key={i}
                        className={`truncate rounded px-1 py-px text-[10px] leading-4 font-medium ${
                          isSelected
                            ? "bg-white/15 text-white"
                            : event.important && !event.done
                              ? "bg-red-50 text-bad-ink"
                              : event.kind === "promemoria"
                                ? "bg-neutral-950 text-white"
                                : "bg-neutral-100 text-neutral-600"
                        } ${event.done ? "line-through opacity-60" : ""}`}
                      >
                        {event.title}
                      </span>
                    ))}
                    {list.length > 2 && <span className={`px-1 text-[10px] ${isSelected ? "text-neutral-300" : "text-neutral-500"}`}>+{list.length - 2} altri</span>}
                  </span>
                  {important && <span className="sr-only">(importante)</span>}
                </Link>
              );
            })}
          </div>
          <div className="mt-4 flex flex-wrap gap-x-4 gap-y-1.5 text-[11px] text-neutral-500">
            <span className="flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm bg-neutral-950" /> promemoria
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm bg-red-50 ring-1 ring-bad-ink" /> importante
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm bg-neutral-200" /> scadenze del gestionale
            </span>
          </div>
        </div>

        <div className="panel min-w-0 p-5 sm:p-6">
          <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="section-kicker">{selected === today ? "Oggi" : "Giorno"}</p>
              <h2 className="section-title first-letter:uppercase">{dayTitle(selected)}</h2>
            </div>
            <NewReminder people={people ?? []} day={selected} label="Aggiungi" secondary />
          </div>
          {dayEvents.length === 0 ? (
            <p className="py-6 text-center text-sm text-neutral-500">Nessuna scadenza e nessun promemoria in questo giorno.</p>
          ) : (
            <ul className="divide-y divide-neutral-100">
              {dayEvents.map((event, i) => (
                <li key={i} className="py-3">
                  <Link href={event.url} className="group flex items-start gap-3">
                    <span
                      className={`mt-1 h-2.5 w-2.5 shrink-0 rounded-full ${
                        event.important && !event.done ? "bg-bad-ink" : event.kind === "promemoria" ? "bg-neutral-950" : "bg-neutral-300"
                      }`}
                    />
                    <span className="min-w-0 flex-1">
                      <span className="flex flex-wrap items-center gap-x-2 text-[10px] font-semibold tracking-[.12em] text-neutral-500 uppercase">
                        {KIND_LABELS[event.kind]}
                        {event.time && <span className="tracking-normal normal-case">alle {shortTime(event.time)}</span>}
                        {event.important && !event.done && <span className="text-bad-ink">importante</span>}
                        {event.done && <span>fatto</span>}
                      </span>
                      <span className={`block text-sm font-semibold break-words group-hover:underline ${event.done ? "text-neutral-400 line-through" : "text-neutral-950"}`}>
                        {event.title}
                      </span>
                      <span className="block text-xs break-words text-neutral-500">{event.detail}</span>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>

      <section className="panel p-5 sm:p-6">
        <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
          <div>
            <p className="section-kicker">Staff</p>
            <h2 className="section-title">Cose da fare</h2>
          </div>
          <FilterTabs
            label="Da fare o fatte"
            tabs={[
              { href: href({ vista: undefined }), label: "Da fare", count: openCount ?? undefined, active: !done },
              { href: href({ vista: "fatti" }), label: "Fatte", active: done },
            ]}
          />
        </div>
        <TodoList reminders={reminders ?? []} people={people ?? []} today={today} done={done} />
      </section>
    </div>
  );
}
