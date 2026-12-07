// Charts for the dashboard and projections: SVG generated on the server, with
// no libraries (ADR-0005: the Content-Security-Policy blocks styles written
// into the page, while SVG attributes like x and width are allowed).
//
// Colors (ADR-0023): the rest of the app is black and white like the design
// prototype, the charts use green: solid green = better or in profit, light
// green = worse, grey = the comparison period, losses and costs taken off.
// Always together with an arrow and a sign (▲ +9%), never color alone. Hovering
// over a column, a slice or a row shows a tooltip with the exact numbers right
// away (ColumnTips, RowTip: CSS only); the native SVG <title> appeared after a
// second and only on the thin bar. Numbers that are not obvious at a glance
// have an explanation (Hint).

import Link from "next/link";
import type { ReactNode } from "react";

import { formatEuro } from "@/lib/format";
import { downClass, upClass } from "@/lib/ui";

import Hint from "./hint";

const GOOD = "#3f9d5c";
const BAD = "#a3d4b0";
const PREVIOUS = "#d4d4d4";
const NEUTRAL = "#3f9d5c";
// Losses and costs taken off: grey, so they are not confused with the green.
const LOSS = "#a3a3a3";
const MONTHS = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"];
const MONTH_NAMES = [
  "gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno",
  "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre",
];

const compact = new Intl.NumberFormat("it-IT", { notation: "compact", maximumFractionDigits: 1 });

const whole = new Intl.NumberFormat("it-IT", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });

export function wholeEuro(value: number): string {
  return whole.format(value);
}

// "142k €": for chart labels, where space is tight.
export function shortEuro(value: number): string {
  return `${compact.format(value)} €`;
}

// The change against the comparison period, ready to show. better: true if the
// change is good news (for costs it is the opposite: spending more is worse).
export function change(value: number, previous: number | null | undefined, higherIsBetter = true) {
  if (previous === null || previous === undefined) return null;
  const diff = value - previous;
  const pct = previous === 0 ? null : (diff / Math.abs(previous)) * 100;
  const better = higherIsBetter ? diff >= 0 : diff <= 0;
  const arrow = diff >= 0 ? "▲" : "▼";
  const sign = diff >= 0 ? "+" : "−";
  const text = pct === null ? `${arrow} ${sign}${shortEuro(Math.abs(diff))}` : `${arrow} ${sign}${Math.abs(pct).toFixed(1).replace(".", ",")}%`;
  return { diff, pct, better, text };
}

export function Delta({
  value,
  previous,
  higherIsBetter = true,
  compareLabel,
  align = "right",
}: {
  value: number;
  previous: number | null | undefined;
  higherIsBetter?: boolean;
  compareLabel: string;
  align?: "left" | "right" | "center";
}) {
  const c = change(value, previous, higherIsBetter);
  if (!c) return null;
  return (
    <Hint
      align={align}
      text={`Rispetto a ${compareLabel}: prima ${formatEuro(previous ?? 0)}, adesso ${formatEuro(value)} (${c.diff >= 0 ? "+" : "−"}${formatEuro(Math.abs(c.diff))}).`}
    >
      <span className={`whitespace-nowrap tabular-nums ${c.better ? upClass : downClass}`}>{c.text}</span>
    </Hint>
  );
}

// "€ 684K", "€ 2,84M": the amounts on the number cards, as in the design
// prototype (ADR-0023). The exact value is always in the explanation.
export function compactEuro(value: number): string {
  const abs = Math.abs(value);
  const sign = value < 0 ? "−" : "";
  if (abs >= 1_000_000) return `${sign}€ ${(abs / 1_000_000).toFixed(2).replace(".", ",")}M`;
  if (abs >= 10_000) return `${sign}€ ${Math.round(abs / 1000)}K`;
  return `${sign}€ ${Math.round(abs).toLocaleString("it-IT")}`;
}

// A chart panel, as in the prototype: small overline, title, an optional
// control on the right, then the content.
export function ChartCard({
  title,
  kicker,
  hint,
  action,
  children,
  className = "",
}: {
  title: string;
  kicker?: string;
  hint?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`panel flex min-w-0 flex-col p-5 sm:p-6 ${className}`}>
      <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          {kicker && <p className="section-kicker">{kicker}</p>}
          <h2 className="section-title">
            {hint ? (
              <Hint text={hint} align="left" icon>
                {title}
              </Hint>
            ) : (
              title
            )}
          </h2>
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

// The prototype's "metric card": label at the top, big number at the bottom
// left, pill on the right (black if it is good news, grey if not, always with
// an arrow and a sign). The dark one highlights the page's main number. The "i"
// explains where the number comes from.
export function Metric({
  label,
  value,
  pill,
  pillGood = true,
  hint,
  dark = false,
  footer,
  className = "",
}: {
  label: string;
  value: string;
  pill?: string | null;
  pillGood?: boolean;
  hint?: string;
  dark?: boolean;
  footer?: ReactNode;
  className?: string;
}) {
  return (
    <div className={`metric-card flex min-w-0 flex-col ${dark ? "border-neutral-900! bg-neutral-900 text-white" : ""} ${className}`}>
      <div className="flex items-center justify-between gap-2">
        <span className={`text-xs font-medium ${dark ? "text-neutral-400" : "text-neutral-500"}`}>{label}</span>
        {hint && (
          <span className={dark ? "text-neutral-500" : "text-neutral-400"}>
            <Hint text={hint} align="right" icon />
          </span>
        )}
      </div>
      {/* flex-wrap: in a narrow card (two per row on the phone) the change goes
          under the amount instead of cutting it off. */}
      <div className="mt-3 flex flex-wrap items-end justify-between gap-x-4 gap-y-1.5 sm:mt-5">
        <strong className="min-w-0 truncate text-[21px] font-semibold sm:text-[25px] tracking-[-.04em] tabular-nums">{value}</strong>
        {pill && (
          <span
            className={`shrink-0 rounded-full px-2 py-1 text-[10px] font-semibold whitespace-nowrap ${
              dark ? "bg-white/10 text-white" : pillGood ? "bg-neutral-950 text-white" : "bg-neutral-200 text-neutral-700"
            }`}
          >
            {pill}
          </span>
        )}
      </div>
      {footer && <div className={`mt-3 text-[11px] ${dark ? "text-neutral-400" : "text-neutral-400"}`}>{footer}</div>}
    </div>
  );
}

// An amount with the change against the comparison period, in the Metric.
export function KpiTile({
  label,
  value,
  previous,
  hint,
  compareLabel,
  higherIsBetter = true,
  dark = false,
  footer,
  className = "",
}: {
  label: string;
  value: number;
  previous?: number | null;
  hint: string;
  compareLabel: string;
  higherIsBetter?: boolean;
  dark?: boolean;
  footer?: ReactNode;
  className?: string;
}) {
  const c = previous === undefined ? null : change(value, previous, higherIsBetter);
  return (
    <Metric
      label={label}
      value={compactEuro(value)}
      pill={c?.text}
      pillGood={c?.better ?? true}
      hint={`${hint} Valore esatto: ${formatEuro(value)}.${c ? ` ${compareLabel}: ${formatEuro(previous ?? 0)}.` : ""}`}
      dark={dark}
      footer={footer}
      className={className}
    />
  );
}

function monthLabel(month: string, withYear: boolean): string {
  const [year, m] = month.split("-");
  return withYear ? `${MONTHS[Number(m) - 1]} ${year.slice(2)}` : MONTHS[Number(m) - 1];
}

// Month-by-month columns: the month margin (green if better than the comparison
// month, red if worse) next to the comparison month (grey). Partial months are
// hatched.
export function MonthColumns({
  months,
  compareLabel,
  id,
}: {
  months: { month: string; margin: number; previous: number | null; partial: boolean }[];
  compareLabel: string;
  id: string;
}) {
  if (months.length === 0) return <p className="text-sm text-muted">Nessun dato nel periodo.</p>;
  const slot = 40;
  const W = months.length * slot;
  const H = 190;
  const top = 18;
  const bottom = 24;
  const values = months.flatMap((m) => [m.margin, m.previous ?? 0]);
  const max = Math.max(...values, 1);
  const min = Math.min(...values, 0);
  const plotH = H - top - bottom;
  const y = (v: number) => top + ((max - v) / (max - min)) * plotH;
  const zero = y(0);
  const manyYears = new Set(months.map((m) => m.month.slice(0, 4))).size > 1;
  const step = months.length > 24 ? 3 : months.length > 13 ? 2 : 1;
  const hasPrevious = months.some((m) => m.previous !== null);
  const better = months.filter((m) => !m.partial && m.previous !== null && m.margin >= m.previous).length;
  const worse = months.filter((m) => !m.partial && m.previous !== null && m.margin < m.previous).length;

  return (
    <>
      <div className="mb-2 flex flex-wrap gap-4 text-xs text-muted">
        {hasPrevious ? (
          <>
            <Legend color={GOOD}>meglio</Legend>
            <Legend color={BAD}>peggio</Legend>
            <Legend color={PREVIOUS}>{compareLabel}</Legend>
          </>
        ) : (
          <Legend color={NEUTRAL}>margine del mese</Legend>
        )}
        <Legend hatched>mese non intero</Legend>
      </div>
      <div className="relative hidden md:block">
      <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" role="img" aria-label="Margine mese per mese">
        <defs>
          <pattern id={`${id}-hatch`} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="6" height="6" fill="#ffffff" />
            <rect width="2.5" height="6" fill="#a3a3a3" />
          </pattern>
        </defs>
        <line x1={0} x2={W} y1={zero} y2={zero} stroke="#ededed" />
        {months.map((m, i) => {
          const x = i * slot;
          const c = change(m.margin, m.previous);
          const color = m.previous === null ? NEUTRAL : c && c.better ? GOOD : BAD;
          return (
            <g key={m.month}>
              {m.previous !== null && (
                <rect x={x + 7} y={Math.min(y(m.previous), zero)} width={9} height={Math.abs(zero - y(m.previous))} rx="2" fill={PREVIOUS} />
              )}
              <rect
                x={x + 18}
                y={Math.min(y(m.margin), zero)}
                width={15}
                height={Math.max(Math.abs(zero - y(m.margin)), 1)}
                rx="3"
                fill={m.partial ? `url(#${id}-hatch)` : color}
                stroke={m.partial ? "#a3a3a3" : "none"}
              />
              {i % step === 0 && (
                <text x={x + slot / 2} y={H - 6} textAnchor="middle" fontSize="11" fill="#a3a3a3">
                  {monthLabel(m.month, manyYears && (i === 0 || m.month.endsWith("-01")))}
                </text>
              )}
            </g>
          );
        })}
      </svg>
      <ColumnTips
        tips={months.map((m) => {
          const c = change(m.margin, m.previous);
          return {
            title: `${MONTH_NAMES[Number(m.month.slice(5)) - 1]} ${m.month.slice(0, 4)}`,
            rows: [
              { label: "margine", value: formatEuro(m.margin), color: m.previous === null ? NEUTRAL : c && c.better ? GOOD : BAD, hatched: m.partial },
              ...(m.previous !== null ? [{ label: compareLabel, value: formatEuro(m.previous), color: PREVIOUS }] : []),
            ],
            note: [c ? `variazione ${c.text}` : "", m.partial ? "mese non intero" : ""].filter(Boolean).join(" · ") || undefined,
          };
        })}
      />
      </div>
      {/* On the phone the columns become rows: one month per row. */}
      <MobileBars
        id={id}
        label="Margine mese per mese"
        rows={months.map((m) => {
          const c = change(m.margin, m.previous);
          const color = m.previous === null ? NEUTRAL : c && c.better ? GOOD : BAD;
          return {
            key: m.month,
            label: monthLabel(m.month, manyYears),
            bars: [
              { to: m.margin, color: m.partial ? "#a3a3a3" : color, hatched: m.partial },
              ...(m.previous !== null ? [{ to: m.previous, color: PREVIOUS, thin: true }] : []),
            ],
            value: shortEuro(m.margin),
            sub: c ? <span className={c.better ? upClass : downClass}>{c.text}</span> : m.partial ? "non intero" : undefined,
          };
        })}
      />
      {hasPrevious && (
        <p className="mt-2 text-sm text-muted">
          <span className={upClass}>{better} mesi meglio</span>, <span className={downClass}>{worse} peggio</span> di{" "}
          {compareLabel}.<span className="hidden md:inline"> Passa sopra una colonna per i numeri.</span>
        </p>
      )}
    </>
  );
}

function Legend({ color, hatched, children }: { color?: string; hatched?: boolean; children: ReactNode }) {
  return (
    <span className="flex items-center gap-1.5">
      <svg width="10" height="10" aria-hidden="true">
        {hatched ? (
          <>
            <rect width="10" height="10" rx="2" fill="#ffffff" stroke="#a3a3a3" />
            <line x1="0" y1="10" x2="10" y2="0" stroke="#a3a3a3" strokeWidth="2" />
          </>
        ) : (
          <rect width="10" height="10" rx="2" fill={color} />
        )}
      </svg>
      {children}
    </span>
  );
}

// A column tooltip: title (the month), one row per series with its color and
// value, an optional note (the change).
type Tip = {
  title: string;
  rows: { label: string; value: string; color?: string; hatched?: boolean }[];
  note?: string;
};

// The hover zones over a column chart: one per column, as wide as the column
// and as tall as the chart, so hovering the column (not only the thin bar) is
// enough to see the numbers. They are HTML divs on top of the SVG, laid out
// with flex: all equal like the chart columns, without writing positions into
// the page (the CSP does not allow it). They also open with the Tab key or by
// tapping the column on the phone.
function ColumnTips({ tips }: { tips: Tip[] }) {
  const n = tips.length;
  return (
    <div className="absolute inset-0 flex">
      {tips.map((tip, i) => {
        // At the edges the tooltip opens inwards, so it does not leave the box.
        const position = i < n / 3 ? "left-0" : i >= (n * 2) / 3 ? "right-0" : "left-1/2 -translate-x-1/2";
        const text = [tip.title, ...tip.rows.map((r) => `${r.label} ${r.value}`), tip.note].filter(Boolean).join(", ");
        return (
          <div
            key={`${tip.title}-${i}`}
            tabIndex={0}
            aria-label={text}
            className="group/col relative min-w-0 flex-1 rounded-md outline-none hover:bg-neutral-900/5 focus-visible:bg-neutral-900/5"
          >
            <div
              role="tooltip"
              className={`pointer-events-none absolute bottom-full z-30 mb-1 hidden w-max max-w-[15rem] rounded-lg bg-panel px-3 py-2 text-xs leading-snug text-white shadow-lg group-hover/col:block group-focus/col:block ${position}`}
            >
              <p className="mb-1 font-bold">{tip.title}</p>
              {tip.rows.map((row) => (
                <p key={row.label} className="flex items-center gap-2 tabular-nums">
                  <svg width="8" height="8" aria-hidden="true" className="shrink-0">
                    <rect width="8" height="8" rx="2" fill={row.hatched ? "none" : (row.color ?? "#ffffff")} stroke={row.hatched ? "#ffffff" : "none"} />
                  </svg>
                  <span className="text-neutral-300">{row.label}</span>
                  <span className="ml-auto pl-3 font-semibold">{row.value}</span>
                </p>
              ))}
              {tip.note && <p className="mt-1 text-neutral-300">{tip.note}</p>}
            </div>
          </div>
        );
      })}
    </div>
  );
}

type Row = { label: string; value: number; previous: number | null };

// A ranking: name, bar, value and change on a single row. It shows the first
// rows; the full list is in the Margin section, so the box never grows.
export function RankList({
  rows,
  compareLabel,
  limit = 6,
  valueHint,
  moreHref,
}: {
  rows: Row[];
  compareLabel: string;
  limit?: number;
  valueHint?: string;
  moreHref?: string;
}) {
  if (rows.length === 0) return <p className="text-sm text-muted">Nessun dato nel periodo.</p>;
  const max = Math.max(...rows.map((r) => Math.abs(r.value)), 1);
  const render = (r: Row, index: number) => {
    const w = (Math.abs(r.value) / max) * 100;
    return (
      <li
        key={`${r.label}-${index}`}
        tabIndex={0}
        className="group/row relative grid grid-cols-[minmax(0,1fr)_4.5rem_4.75rem] items-center gap-3 border-t border-line py-2 text-sm outline-none first:border-t-0 hover:bg-neutral-900/5 focus-visible:bg-neutral-900/5"
      >
        <RowTip
          text={
            `${r.label}: ${valueHint ? `${valueHint} ` : ""}${formatEuro(r.value)}` +
            (r.previous !== null ? `; ${compareLabel} ${formatEuro(r.previous)}.` : ".")
          }
        />
        <div className="min-w-0">
          <span className="block truncate font-semibold" title={r.label}>
            {r.label}
          </span>
          <svg viewBox="0 0 100 6" preserveAspectRatio="none" className="mt-1 h-1.5 w-full" aria-hidden="true">
            <rect width={Math.max(w, 0.5)} height="6" rx="1.5" fill={r.value < 0 ? LOSS : NEUTRAL} />
          </svg>
        </div>
        <span className={`text-right font-bold tabular-nums ${r.value < 0 ? downClass : ""}`}>{shortEuro(r.value)}</span>
        <span className="text-right text-xs">
          <Delta value={r.value} previous={r.previous} compareLabel={compareLabel} />
        </span>
      </li>
    );
  };
  return (
    <>
      <ul>{rows.slice(0, limit).map(render)}</ul>
      {rows.length > limit && moreHref && <MoreLink href={moreHref} count={rows.length} />}
    </>
  );
}

// The tooltip of a ranking row: it opens when hovering the whole row (or with
// Tab, or by tapping it on the phone), with the exact numbers.
function RowTip({ text }: { text: string }) {
  return (
    <span
      role="tooltip"
      className="pointer-events-none absolute right-0 bottom-full z-30 mb-1 hidden w-max max-w-[16rem] rounded-lg bg-panel px-3 py-2 text-xs leading-snug font-medium text-white shadow-lg group-hover/row:block group-focus/row:block"
    >
      {text}
    </span>
  );
}

function MoreLink({ href, count }: { href: string; count: number }) {
  return (
    <Link href={href} className="mt-auto pt-3 text-sm font-bold text-neutral-700 hover:text-black">
      Vedi tutti ({count}) nella sezione Margine →
    </Link>
  );
}

// Pie slices: the top 5 by value and the rest together. Colors from the palette
// validated for color-blind readers, in the same order; "Altri" in grey.
// Positive values only: whoever is at a loss has no slice, it shows in the
// list.
const SLICE_COLORS = ["#1d6b3a", "#3f9d5c", "#6cb784", "#a3d4b0", "#cfe9d6"];
const OTHERS = "#ececec";

export function shares(rows: { label: string; value: number }[], top = 5) {
  const positive = rows.filter((r) => r.value > 0).sort((a, b) => b.value - a.value);
  const total = positive.reduce((sum, r) => sum + r.value, 0);
  const head = positive.slice(0, top).map((r, i) => ({ ...r, color: SLICE_COLORS[i] }));
  const rest = positive.slice(top);
  if (rest.length > 0) {
    head.push({ label: `Altri ${rest.length}`, value: rest.reduce((sum, r) => sum + r.value, 0), color: OTHERS });
  }
  return { slices: head, total };
}

// Donut: how the margin splits. Each slice has its own <title> with value and
// percentage; next to it the legend with the same numbers written out.
export function Donut({
  rows,
  centerLabel,
}: {
  rows: { label: string; value: number }[];
  centerLabel: string;
}) {
  const { slices, total } = shares(rows);
  if (total <= 0) return <p className="text-sm text-muted">Nessun margine positivo nel periodo.</p>;
  const R = 80;
  const r = 50;
  const point = (angle: number, radius: number) => [100 + radius * Math.sin(angle), 100 - radius * Math.cos(angle)];
  const pct = (v: number) => `${((v / total) * 100).toFixed(1).replace(".", ",")}%`;
  // The start angle of each slice, computed before drawing.
  const starts = slices.map((_, i) => slices.slice(0, i).reduce((sum, s) => sum + (s.value / total) * Math.PI * 2, 0));
  const arcs = slices.map((slice, i) => {
    const begin = starts[i];
    // A single slice that goes all the way round: a hair less than a full turn.
    const end = begin + Math.min((slice.value / total) * Math.PI * 2, Math.PI * 2 - 0.0001);
    const [x1, y1] = point(begin, R);
    const [x2, y2] = point(end, R);
    const [x3, y3] = point(end, r);
    const [x4, y4] = point(begin, r);
    const large = end - begin > Math.PI ? 1 : 0;
    return { ...slice, d: `M${x1} ${y1} A${R} ${R} 0 ${large} 1 ${x2} ${y2} L${x3} ${y3} A${r} ${r} 0 ${large} 0 ${x4} ${y4} Z` };
  });
  return (
    <div className="flex flex-col items-center gap-5 sm:flex-row sm:items-center">
      <svg viewBox="0 0 200 200" className="h-48 w-48 shrink-0" role="img" aria-label={`Come si divide: ${centerLabel}`}>
        <text x="100" y="96" textAnchor="middle" fontSize="11" fill="#a3a3a3">
          {centerLabel}
        </text>
        <text x="100" y="114" textAnchor="middle" fontSize="16" fontWeight="800" fill="#101114">
          {shortEuro(total)}
        </text>
        {/* Hovering a slice, the center shows its numbers (CSS only: the white
            circle covers the total while the mouse is on the slice). */}
        {arcs.map((slice) => (
          <g key={slice.label} tabIndex={0} aria-label={`${slice.label}: ${formatEuro(slice.value)}, ${pct(slice.value)}`} className="group/slice cursor-help outline-none">
            <path d={slice.d} fill={slice.color} stroke="#ffffff" strokeWidth="2" className="transition-opacity group-hover/slice:opacity-80" />
            <g className="hidden group-hover/slice:block group-focus/slice:block">
              <circle cx="100" cy="100" r="49" fill="#ffffff" />
              <text x="100" y="88" textAnchor="middle" fontSize="10" fill="#a3a3a3">
                {slice.label.length > 22 ? `${slice.label.slice(0, 21)}…` : slice.label}
              </text>
              <text x="100" y="106" textAnchor="middle" fontSize="16" fontWeight="800" fill="#101114">
                {pct(slice.value)}
              </text>
              <text x="100" y="121" textAnchor="middle" fontSize="11" fill="#101114">
                {formatEuro(slice.value)}
              </text>
            </g>
          </g>
        ))}
      </svg>
      <ul className="w-full min-w-0 space-y-1.5 text-sm">
        {slices.map((slice) => (
          <li key={slice.label} className="grid grid-cols-[0.75rem_minmax(0,1fr)_3.5rem_4.5rem] items-center gap-2">
            <svg width="12" height="12" aria-hidden="true">
              <rect width="12" height="12" rx="3" fill={slice.color} />
            </svg>
            <span className="truncate" title={slice.label}>
              {slice.label}
            </span>
            <span className="text-right font-bold tabular-nums">{pct(slice.value)}</span>
            <span className="text-right text-muted tabular-nums">{shortEuro(slice.value)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

type Step = { label: string; value: number; kind: "start" | "plus" | "estimate" | "minus" | "total"; hint: string };

// "Waterfall": where it starts and what is added or taken off to reach the
// result. Each step starts where the previous one ends (dashed line). Green =
// added, striped = estimate, red = taken off.
export function Waterfall({ steps, id }: { steps: Step[]; id: string }) {
  const slot = 110;
  const W = steps.length * slot;
  const H = 230;
  const top = 26;
  const bottom = 8;
  // Where each step ends: the signed sum of the ones before.
  const signed = (step: Step) => (step.kind === "minus" ? -step.value : step.value);
  const bars = steps.map((step, i) => {
    const before = steps.slice(0, i).filter((s) => s.kind !== "total").reduce((sum, s) => sum + signed(s), 0);
    const absolute = step.kind === "start" || step.kind === "total";
    return { ...step, from: absolute ? 0 : before, to: absolute ? step.value : before + signed(step) };
  });
  const values = bars.flatMap((b) => [b.from, b.to, 0]);
  const max = Math.max(...values, 1);
  const min = Math.min(...values, 0);
  const y = (v: number) => top + ((max - v) / (max - min)) * (H - top - bottom);
  const color = { start: GOOD, plus: "#6cb784", estimate: `url(#${id}-hatch)`, minus: LOSS, total: "#1d6b3a" };
  return (
    <>
      <div className="relative hidden md:block">
      <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" role="img" aria-label="Come si arriva al risultato">
        <defs>
          <pattern id={`${id}-hatch`} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="6" height="6" fill="#ffffff" />
            <rect width="2.5" height="6" fill={GOOD} />
          </pattern>
        </defs>
        <line x1={0} x2={W} y1={y(0)} y2={y(0)} stroke="#ededed" />
        {bars.map((bar, i) => {
          const x = i * slot + 16;
          const yTop = Math.min(y(bar.from), y(bar.to));
          const height = Math.max(Math.abs(y(bar.from) - y(bar.to)), 1);
          const sign = bar.kind === "minus" ? "−" : bar.kind === "plus" || bar.kind === "estimate" ? "+" : "";
          return (
            <g key={bar.label}>
              {i > 0 && <line x1={x - 32} x2={x} y1={y(bars[i - 1].to)} y2={y(bars[i - 1].to)} stroke="#a3a3a3" strokeDasharray="3 3" />}
              <rect x={x} y={yTop} width={slot - 32} height={height} rx="4" fill={color[bar.kind]} stroke={bar.kind === "estimate" ? GOOD : "none"} />
              <text x={x + (slot - 32) / 2} y={yTop - 7} textAnchor="middle" fontSize="13" fontWeight="800" fill={bar.kind === "minus" ? "#737373" : "#101114"}>
                {sign}
                {shortEuro(bar.value)}
              </text>
            </g>
          );
        })}
      </svg>
      <ColumnTips
        tips={bars.map((bar) => {
          const sign = bar.kind === "minus" ? "−" : bar.kind === "plus" || bar.kind === "estimate" ? "+" : "";
          return {
            title: bar.label,
            rows: [
              {
                label: bar.kind === "minus" ? "si toglie" : bar.kind === "start" || bar.kind === "total" ? "totale" : "si aggiunge",
                value: `${sign}${formatEuro(bar.value)}`,
                color: bar.kind === "estimate" ? undefined : color[bar.kind],
                hatched: bar.kind === "estimate",
              },
            ],
            note: bar.hint,
          };
        })}
      />
      </div>
      <MobileBars
        id={id}
        wide
        label="Come si arriva al risultato"
        rows={bars.map((bar) => ({
          key: bar.label,
          label: (
            <Hint text={bar.hint} align="left">
              {bar.label}
            </Hint>
          ),
          strong: bar.kind === "total",
          bars: [
            {
              from: bar.from,
              to: bar.to,
              color: bar.kind === "estimate" ? GOOD : color[bar.kind],
              hatched: bar.kind === "estimate",
            },
          ],
          value: `${bar.kind === "minus" ? "−" : bar.kind === "plus" || bar.kind === "estimate" ? "+" : ""}${shortEuro(bar.value)}`,
        }))}
      />
      <div
        className={`mt-1 hidden gap-1 text-center text-xs text-muted md:grid ${["grid-cols-1", "grid-cols-2", "grid-cols-3", "grid-cols-4", "grid-cols-5", "grid-cols-6"][steps.length - 1]}`}
      >
        {steps.map((step) => (
          <Hint key={step.label} text={step.hint}>
            <span className={step.kind === "total" ? "font-bold text-foreground" : ""}>{step.label}</span>
          </Hint>
        ))}
      </div>
    </>
  );
}

// Margin accumulated month by month: the chosen year (up to today) next to the
// two years before, plus the column of the forecast at 31/12.
export function CumulativeColumns({
  year,
  months,
  forecast,
  id,
}: {
  year: number;
  months: { month: number; margin: number; previous: number; beforePrevious: number; future: boolean }[];
  forecast: number;
  id: string;
}) {
  const cum = (key: "margin" | "previous" | "beforePrevious") =>
    months.reduce<number[]>((acc, m) => [...acc, (acc.at(-1) ?? 0) + m[key]], []);
  const current = cum("margin");
  const previous = cum("previous");
  const before = cum("beforePrevious");
  const slot = 50;
  const W = 13 * slot;
  const H = 210;
  const top = 18;
  const bottom = 22;
  const max = Math.max(...current, ...previous, ...before, forecast, 1);
  const min = Math.min(...current, ...previous, ...before, forecast, 0);
  const y = (v: number) => top + ((max - v) / (max - min)) * (H - top - bottom);
  const bar = (x: number, w: number, v: number, fill: string, stroke?: string) => (
    <rect x={x} y={Math.min(y(v), y(0))} width={w} height={Math.max(Math.abs(y(0) - y(v)), 1)} rx="3" fill={fill} stroke={stroke ?? "none"} />
  );
  return (
    <>
      <div className="mb-2 flex flex-wrap gap-4 text-xs text-muted">
        <Legend color={GOOD}>{year}</Legend>
        <Legend color="#a3a3a3">{year - 1}</Legend>
        <Legend color="#e5e5e5">{year - 2}</Legend>
        <Legend hatched>previsto al 31/12</Legend>
      </div>
      <div className="relative hidden md:block">
      <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" role="img" aria-label="Margine accumulato mese per mese">
        <defs>
          <pattern id={`${id}-hatch`} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="6" height="6" fill="#ffffff" />
            <rect width="2.5" height="6" fill={GOOD} />
          </pattern>
        </defs>
        <line x1={0} x2={W} y1={y(0)} y2={y(0)} stroke="#ededed" />
        {months.map((m, i) => {
          const x = i * slot;
          return (
            <g key={m.month}>
              {bar(x + 6, 9, before[i], "#e5e5e5")}
              {bar(x + 16, 9, previous[i], "#a3a3a3")}
              {!m.future && bar(x + 26, 16, current[i], GOOD)}
              <text x={x + slot / 2} y={H - 6} textAnchor="middle" fontSize="11" fill="#a3a3a3">
                {MONTHS[m.month - 1]}
              </text>
            </g>
          );
        })}
        {bar(12 * slot + 12, 26, forecast, `url(#${id}-hatch)`, GOOD)}
        <text x={12 * slot + 25} y={H - 6} textAnchor="middle" fontSize="11" fontWeight="700" fill="#101114">
          31/12
        </text>
      </svg>
      <ColumnTips
        tips={[
          ...months.map((m, i) => ({
            title: `Da gennaio a fine ${MONTH_NAMES[m.month - 1]}`,
            rows: [
              { label: String(year), value: m.future ? "ancora da venire" : formatEuro(current[i]), color: GOOD },
              { label: String(year - 1), value: formatEuro(previous[i]), color: "#a3a3a3" },
              { label: String(year - 2), value: formatEuro(before[i]), color: "#e5e5e5" },
            ],
            note: "margine accumulato dall'inizio dell'anno",
          })),
          {
            title: `Previsto al 31/12/${year}`,
            rows: [
              { label: "previsto", value: formatEuro(forecast), hatched: true },
              { label: `${year - 1} intero`, value: formatEuro(previous.at(-1) ?? 0), color: "#a3a3a3" },
            ],
            note: change(forecast, previous.at(-1) ?? 0)?.text,
          },
        ]}
      />
      </div>
      <MobileBars
        id={id}
        label="Margine accumulato mese per mese"
        rows={[
          ...months.map((m, i) => ({
            key: String(m.month),
            label: MONTHS[m.month - 1],
            bars: [
              ...(!m.future ? [{ to: current[i], color: GOOD }] : []),
              { to: previous[i], color: "#a3a3a3", thin: true },
              { to: before[i], color: "#e5e5e5", thin: true },
            ],
            value: m.future ? "—" : shortEuro(current[i]),
            sub: `${year - 1}: ${shortEuro(previous[i])}`,
          })),
          {
            key: "previsto",
            label: "31/12",
            strong: true,
            bars: [
              { to: forecast, color: GOOD, hatched: true },
              { to: previous.at(-1) ?? 0, color: "#a3a3a3", thin: true },
            ],
            value: shortEuro(forecast),
            sub: "previsto",
          },
        ]}
      />
    </>
  );
}

// Column charts on the phone: in 350 px the columns of 12 or more months get
// thin and the labels unreadable, and there is no mouse to hover with. Here
// each column is a row: the name on the left, horizontal bars in the middle
// (the first solid, the others thin for the comparison), the amount written on
// the right. All bars use the same scale, with zero marked when there are
// negative values. Only below 768 px (md:hidden); above that the columns stay.
type MobileBar = { from?: number; to: number; color: string; hatched?: boolean; thin?: boolean };
export type MobileRow = { key: string; label: ReactNode; bars: MobileBar[]; value: ReactNode; sub?: ReactNode; strong?: boolean };

// className: "md:hidden" (the default) for charts that have columns above 768
// px; "" where rows work at every width.
export function MobileBars({
  rows,
  id,
  label,
  wide = false,
  className = "md:hidden",
}: {
  rows: MobileRow[];
  id: string;
  label: string;
  wide?: boolean;
  className?: string;
}) {
  const ends = rows.flatMap((row) => row.bars.flatMap((bar) => [bar.from ?? 0, bar.to]));
  const max = Math.max(...ends, 0);
  const min = Math.min(...ends, 0);
  const span = max - min || 1;
  const x = (v: number) => ((v - min) / span) * 100;
  return (
    <ul aria-label={label} className={className}>
      {rows.map((row, i) => (
        <li
          key={row.key}
          className={`grid ${wide ? "grid-cols-[6.5rem_minmax(0,1fr)_auto]" : "grid-cols-[3.25rem_minmax(0,1fr)_auto]"} items-center gap-3 border-t border-line py-2.5 first:border-t-0`}
        >
          <span className={`min-w-0 text-xs ${row.strong ? "font-bold text-neutral-950" : "font-semibold text-neutral-500"}`}>{row.label}</span>
          <div className="flex min-w-0 flex-col gap-1">
            {row.bars.map((bar, j) => {
              const a = x(bar.from ?? 0);
              const b = x(bar.to);
              const pattern = `${id}-riga-${i}-${j}`;
              return (
                <svg key={j} viewBox="0 0 100 8" preserveAspectRatio="none" className={`block w-full ${bar.thin ? "h-1.5" : "h-3"}`} aria-hidden="true">
                  {bar.hatched && (
                    <defs>
                      <pattern id={pattern} width="3" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                        <rect width="3" height="8" fill="#ffffff" />
                        <rect width="1.2" height="8" fill={bar.color} />
                      </pattern>
                    </defs>
                  )}
                  {!bar.thin && <rect width="100" height="8" rx="1.5" fill="#f5f5f5" />}
                  {min < 0 && <line x1={x(0)} x2={x(0)} y1="0" y2="8" stroke="#a3a3a3" strokeWidth="1" vectorEffect="non-scaling-stroke" />}
                  <rect
                    x={Math.min(a, b)}
                    width={Math.max(Math.abs(b - a), 0.8)}
                    height="8"
                    rx="1.5"
                    fill={bar.hatched ? `url(#${pattern})` : bar.color}
                    stroke={bar.hatched ? bar.color : "none"}
                    strokeWidth="1"
                    vectorEffect="non-scaling-stroke"
                  />
                </svg>
              );
            })}
          </div>
          <div className="text-right">
            <strong className="block text-sm font-semibold whitespace-nowrap tabular-nums">{row.value}</strong>
            {row.sub && <span className="block text-[11px] whitespace-nowrap text-neutral-500 tabular-nums">{row.sub}</span>}
          </div>
        </li>
      ))}
    </ul>
  );
}
