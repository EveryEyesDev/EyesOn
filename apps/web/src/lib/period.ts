// The period chosen in the filters (ADR-0021): a preset (this year, last year,
// last 12 months, everything) or any two dates, even in different years, plus
// the period to compare it with. It travels in the URL
// (?periodo=date&dal=2025-10-09&al=2026-12-03&confronto=anno) so a view can be
// bookmarked.

import type { Compare } from "./types";

export type Preset = "anno" | "scorso" | "12mesi" | "tutto" | "date";

export const PRESETS: { value: Preset; label: string }[] = [
  { value: "anno", label: "Quest'anno" },
  { value: "scorso", label: "Anno scorso" },
  { value: "12mesi", label: "12 mesi" },
  { value: "tutto", label: "Tutto" },
  { value: "date", label: "Date" },
];

export const COMPARE_LABELS: Record<Compare, string> = {
  anno: "stesso periodo, anno prima",
  precedente: "periodo subito prima",
  nessuno: "nessun confronto",
};

export type PeriodParams = { periodo?: string; dal?: string; al?: string; confronto?: string };

export type Period = {
  preset: Preset;
  start: string; // "2025-10-09"
  end: string;
  compare: Compare;
};

const ISO = /^\d{4}-\d{2}-\d{2}$/;

// Today's date in Italy, as "2026-12-03" (en-CA writes exactly that).
export function todayIso(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Rome" }).format(new Date());
}

function shiftYear(iso: string, years: number): string {
  const [y, m, d] = iso.split("-").map(Number);
  // 29 February of a leap year becomes the 28th.
  const day = m === 2 && d === 29 ? 28 : d;
  return `${y + years}-${String(m).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

function nextDay(iso: string): string {
  const date = new Date(`${iso}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + 1);
  return date.toISOString().slice(0, 10);
}

export function resolvePeriod(params: PeriodParams, today = todayIso()): Period {
  const year = Number(today.slice(0, 4));
  let preset = (PRESETS.find((p) => p.value === params.periodo)?.value ?? "anno") as Preset;
  let start = `${year}-01-01`;
  let end = today;
  if (preset === "scorso") {
    start = `${year - 1}-01-01`;
    end = `${year - 1}-12-31`;
  } else if (preset === "12mesi") {
    start = nextDay(shiftYear(today, -1));
  } else if (preset === "tutto") {
    // The backend starts from the year of the first imported document.
    start = "2020-01-01";
  } else if (preset === "date") {
    if (params.dal && params.al && ISO.test(params.dal) && ISO.test(params.al) && params.dal <= params.al) {
      start = params.dal;
      end = params.al;
    } else {
      preset = "anno";
    }
  }
  const allowed: Compare[] = ["anno", "precedente", "nessuno"];
  const compare = allowed.find((c) => c === params.confronto) ?? (preset === "tutto" ? "nessuno" : "anno");
  return { preset, start, end, compare };
}

// The parameters for the backend API.
export function periodQuery(period: Period): string {
  return new URLSearchParams({ start: period.start, end: period.end, compare: period.compare }).toString();
}

// "09/10/2025 – 03/12/2026"
export function periodLabel(start: string, end: string): string {
  const fmt = (iso: string) => iso.split("-").reverse().join("/");
  return `${fmt(start)} – ${fmt(end)}`;
}

// The URL parameters to reopen the same period on another page (e.g. from the
// dashboard to the Margin section).
export function periodParams(period: Period): Record<string, string> {
  const params: Record<string, string> = { periodo: period.preset, confronto: period.compare };
  if (period.preset === "date") {
    params.dal = period.start;
    params.al = period.end;
  }
  return params;
}
