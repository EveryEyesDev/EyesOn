import Link from "next/link";

// Warning: the period or the comparison touch years never imported from Fatture
// in Cloud. Without that year's invoices the totals are incomplete and the
// changes mean nothing: better to say so than to show a +300%.
export default function MissingYears({ years }: { years: number[] }) {
  if (years.length === 0) return null;
  const list = years.length === 1 ? `del ${years[0]}` : `di questi anni: ${years.join(", ")}`;
  return (
    <p role="status" className="mb-5 rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-900">
      <span className="font-bold">Mancano le fatture {list}</span>: non sono mai state importate da Fatture in Cloud. I numeri e le
      variazioni che riguardano {years.length === 1 ? "quell'anno" : "quegli anni"} non sono affidabili. Si importano da{" "}
      <Link href="/fatturazione" className="font-semibold underline underline-offset-2">
        Fatturazione
      </Link>
      , «Anno da importare».
    </p>
  );
}
