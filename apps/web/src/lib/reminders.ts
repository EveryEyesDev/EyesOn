// Calendar and reminders (ADR-0026): event type names and date arithmetic.
// Dates are "YYYY-MM-DD" strings and are computed in UTC: this way the server
// time zone never moves a day.
import type { CalendarKind } from "./types";

export const KIND_LABELS: Record<CalendarKind, string> = {
  promemoria: "Promemoria",
  spot: "Spot",
  contratto: "Contratto",
  proforma: "Proforma",
  costo: "Costo fisso",
};

export const MONTH_NAMES = [
  "gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno",
  "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre",
];
export const WEEKDAYS = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"];
const WEEKDAY_NAMES = ["domenica", "lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato"];

function parse(iso: string): Date {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d));
}

function iso(day: Date): string {
  return day.toISOString().slice(0, 10);
}

export function addDays(value: string, days: number): string {
  const day = parse(value);
  day.setUTCDate(day.getUTCDate() + days);
  return iso(day);
}

// "2026-11" → the month before or after.
export function shiftMonth(month: string, by: number): string {
  const [y, m] = month.split("-").map(Number);
  const day = new Date(Date.UTC(y, m - 1 + by, 1));
  return iso(day).slice(0, 7);
}

// The days of the month grid: from the Monday before the 1st to the Sunday
// after the last day (5 or 6 weeks).
export function monthGrid(month: string): string[] {
  const first = parse(`${month}-01`);
  const start = addDays(iso(first), -((first.getUTCDay() + 6) % 7));
  const last = parse(`${shiftMonth(month, 1)}-01`);
  last.setUTCDate(0);
  const end = addDays(iso(last), (7 - last.getUTCDay()) % 7);
  const days: string[] = [];
  for (let day = start; day <= end; day = addDays(day, 1)) days.push(day);
  return days;
}

export function monthTitle(month: string): string {
  const [y, m] = month.split("-").map(Number);
  return `${MONTH_NAMES[m - 1]} ${y}`;
}

// "giovedì 19 novembre"
export function dayTitle(value: string): string {
  const day = parse(value);
  return `${WEEKDAY_NAMES[day.getUTCDay()]} ${day.getUTCDate()} ${MONTH_NAMES[day.getUTCMonth()]}`;
}

// "09:30:00" → "09:30"
export function shortTime(value: string | null): string {
  return value ? value.slice(0, 5) : "";
}
