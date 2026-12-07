// Italian formatting of amounts and dates, the same across the whole app.

const euro = new Intl.NumberFormat("it-IT", { style: "currency", currency: "EUR" });
const day = new Intl.DateTimeFormat("it-IT", { dateStyle: "short", timeZone: "Europe/Rome" });
const dayTime = new Intl.DateTimeFormat("it-IT", {
  dateStyle: "short",
  timeStyle: "short",
  timeZone: "Europe/Rome",
});

// The backend sends amounts as text ("1220.00") so as not to lose precision:
// they are turned into numbers only to display them.
export function formatEuro(value: string | number): string {
  return euro.format(Number(value));
}

export function formatDate(value: string): string {
  // Dates without a time ("2026-03-01") must be read as noon, otherwise the
  // time zone can move them to the day before.
  return day.format(new Date(value.length === 10 ? `${value}T12:00:00` : value));
}

export function formatDateTime(value: string): string {
  return dayTime.format(new Date(value));
}
