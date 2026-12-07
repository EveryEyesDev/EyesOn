import Link from "next/link";

// Paginated lists: with real data the lists get long, here one piece is shown
// at a time. The page travels in the URL (?pagina=2), together with the other
// filters, so you can go back. Look from the design prototype (ADR-0023):
// "Mostrati 1–20 di 128" and the page numbers ("page-button").

export const PAGE_SIZE = 12;

export function pageOf<T>(items: T[], pageParam: string | undefined, size = PAGE_SIZE) {
  const pages = Math.max(1, Math.ceil(items.length / size));
  const page = Math.min(Math.max(1, Number(pageParam) || 1), pages);
  return { items: items.slice((page - 1) * size, page * size), page, pages, total: items.length, size };
}

// Which numbers to show: the first, the last and those near the current page;
// "…" where it skips. E.g. 1 … 4 5 6 … 19.
function numbers(page: number, pages: number): (number | "…")[] {
  const sorted = [...new Set([1, pages, page - 1, page, page + 1])].filter((n) => n >= 1 && n <= pages).sort((a, b) => a - b);
  const out: (number | "…")[] = [];
  sorted.forEach((n, i) => {
    if (i > 0 && n - sorted[i - 1] > 1) out.push("…");
    out.push(n);
  });
  return out;
}

export default function Pager({
  page,
  pages,
  total,
  params,
  name = "pagina",
  size = PAGE_SIZE,
  noun = "elementi",
  inPanel = false,
}: {
  page: number;
  pages: number;
  total: number;
  // The page's other filters, to keep in the links.
  params: Record<string, string | undefined>;
  name?: string;
  // Rows per page, to write "Mostrati 21–40".
  size?: number;
  // What is being counted ("documenti", "contratti"...).
  noun?: string;
  // Inside a list panel: with the line above, as in the prototype.
  inPanel?: boolean;
}) {
  if (total === 0 || (!inPanel && pages <= 1)) return null;
  const href = (target: number) => {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) if (value) query.set(key, value);
    query.set(name, String(target));
    return `?${query.toString()}`;
  };
  const first = (page - 1) * size + 1;
  const last = Math.min(page * size, total);
  return (
    <nav
      aria-label="Pagine"
      className={`flex flex-col items-center justify-between gap-3 text-xs text-neutral-400 sm:flex-row ${
        inPanel ? "border-t border-neutral-100 px-5 py-4" : "mt-3 px-1"
      }`}
    >
      <span className="tabular-nums">
        Mostrati {first}–{last} di {total} {noun}
      </span>
      {pages > 1 && (
        <div className="flex items-center gap-1">
          {page > 1 ? (
            <Link href={href(page - 1)} scroll={false} aria-label="Pagina precedente" className="page-button">
              ‹
            </Link>
          ) : (
            <span className="page-button opacity-40">‹</span>
          )}
          {numbers(page, pages).map((n, i) =>
            n === "…" ? (
              <span key={`salto-${i}`} className="px-1">
                …
              </span>
            ) : (
              <Link key={n} href={href(n)} scroll={false} aria-current={n === page ? "page" : undefined} className={`page-button ${n === page ? "active" : ""}`}>
                {n}
              </Link>
            ),
          )}
          {page < pages ? (
            <Link href={href(page + 1)} scroll={false} aria-label="Pagina successiva" className="page-button">
              ›
            </Link>
          ) : (
            <span className="page-button opacity-40">›</span>
          )}
        </div>
      )}
    </nav>
  );
}
