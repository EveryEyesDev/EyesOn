"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import Dropdown from "@/components/dropdown";
import { send } from "@/lib/api";
import { formatDate, formatEuro } from "@/lib/format";
import { itemLabel } from "@/lib/open-items";
import type { BankMovement, CostCategory, CostItem, OpenItem } from "@/lib/types";
import { errorClass, secondaryButtonClass } from "@/lib/ui";

import OccasionalCostDialog from "./occasional-cost";

// Matches a movement by hand (ADR-0009):
// - an incoming one to an invoice or proforma to collect;
// - an outgoing one to a received invoice, to an installment of a fixed cost
//   already entered (November's salary) or to a new one-off cost born from the
//   movement (fees, stamp duty, bank charges).
// An amount smaller than what is left is a deposit: the item stays open.
//
// The most likely items come first: the operator named in the reference, then
// the closest amount. It is only the list order: whoever matches decides.
const GENERIC = new Set(["srl", "srls", "spa", "snc", "sas", "centro", "commerciale", "gestione", "gestioni", "immobiliare", "management", "servizi", "italia"]);
const NEW_COST = "nuovo-costo";
const DAY = 24 * 60 * 60 * 1000;
// The installments an outgoing movement can pay: from 45 days before to 15
// after (as in the backend).
const BEFORE_DAYS = 45;
const AFTER_DAYS = 15;

function words(text: string): Set<string> {
  return new Set(
    text
      .toLowerCase()
      .split(/[^\p{L}\p{N}]+/u)
      .filter((w) => w.length >= 3 && !GENERIC.has(w)),
  );
}

export default function MovementMatch({
  movement,
  incoming,
  outgoing,
  costItems,
  categories,
}: {
  movement: BankMovement;
  incoming: OpenItem[];
  outgoing: OpenItem[];
  costItems: CostItem[];
  categories: CostCategory[];
}) {
  const router = useRouter();
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);

  async function run(path: string, body?: unknown) {
    setError("");
    const result = await send("POST", path, body);
    if (result.ok) router.refresh();
    else setError(result.message);
  }

  if (movement.matched) {
    return (
      <div className="space-y-1">
        <p className="text-sm">
          {movement.match_label} <span className="text-neutral-500">({movement.match_method})</span>
        </p>
        <button
          type="button"
          onClick={() => {
            const text = movement.creates_cost
              ? "Sciogliere l'abbinamento? Il costo occasionale nato da questo movimento verrà cancellato."
              : "Sciogliere l'abbinamento? Il documento o la rata tornano da pagare per questo importo.";
            if (window.confirm(text)) run(`/api/bank/movements/${movement.id}/unlink`);
          }}
          className={secondaryButtonClass}
        >
          Sciogli
        </button>
        {error && <p className={errorClass}>{error}</p>}
      </div>
    );
  }
  const amount = Math.abs(Number(movement.amount));
  const income = Number(movement.amount) > 0;
  const said = words(movement.description);
  const fits = (income ? incoming : outgoing).filter((item) => Number(item.left) >= amount && item.date <= movement.booking_date);
  const named = (name: string) => [...words(name)].some((w) => said.has(w));
  const closeness = (left: string) => Math.abs(Number(left) - amount);
  const sorted = [...fits].sort((a, b) => Number(named(b.counterparty)) - Number(named(a.counterparty)) || closeness(a.left) - closeness(b.left));
  const booked = new Date(`${movement.booking_date}T00:00:00`).getTime();
  const rates = income
    ? []
    : costItems
        .filter((item) => {
          const days = (new Date(`${item.date}T00:00:00`).getTime() - booked) / DAY;
          return Number(item.left) >= amount && days >= -BEFORE_DAYS && days <= AFTER_DAYS;
        })
        .sort((a, b) => Number(named(b.description)) - Number(named(a.description)) || closeness(a.left) - closeness(b.left));

  // Invoices and fixed cost installments in a single list, most likely first:
  // named in the reference, then same or closest amount, then the date closest
  // to the movement (November's salary before October's).
  const ranked = [
    ...sorted.map((item) => ({
      value: item.key,
      named: named(item.counterparty),
      gap: closeness(item.left),
      days: Math.abs(new Date(`${item.date}T00:00:00`).getTime() - booked) / DAY,
      label: `${item.counterparty} · ${itemLabel(item)}${item.centers.length ? ` · ${item.centers.join(", ")}` : ""} · ${
        Number(item.paid) > 0 ? `resta ${formatEuro(item.left)} di ${formatEuro(item.total)}` : formatEuro(item.total)
      }`,
    })),
    ...rates.map((item) => ({
      value: item.key,
      named: named(item.description) || named(item.category),
      gap: closeness(item.left),
      days: Math.abs(new Date(`${item.date}T00:00:00`).getTime() - booked) / DAY,
      label: `Costo fisso · ${item.description} · ${item.kind === "ricorrente" ? `rata del ${formatDate(item.date)}` : formatDate(item.date)} · ${
        Number(item.left) < Number(item.amount) ? `resta ${formatEuro(item.left)} di ${formatEuro(item.amount)}` : formatEuro(item.amount)
      }`,
    })),
  ].sort((a, b) => Number(b.named) - Number(a.named) || a.gap - b.gap || a.days - b.days);
  const options = [
    // Expenses without an invoice (fees, stamp duty) are the most frequent: on
    // top.
    ...(income ? [] : [{ value: NEW_COST, label: "+ Nuovo costo occasionale (commissioni, bolli, spese bancarie…)" }]),
    ...ranked.slice(0, 40).map(({ value, label }) => ({ value, label })),
  ];
  if (options.length === 0) {
    return <p className="text-xs text-neutral-400">Niente da incassare con questo importo</p>;
  }
  // A received invoice with the same amount: the movement probably pays it, and
  // one more one-off cost would count the expense twice.
  const sameInvoice = sorted.find((item) => Number(item.left) === amount);
  return (
    <div className="space-y-1">
      <Dropdown
        label="Abbina a"
        value=""
        placeholder={income ? "una fattura o un proforma…" : "una spesa o un costo…"}
        ariaLabel={income ? "Abbina a una fattura o un proforma" : "Abbina a una spesa o a un costo fisso"}
        alignRight
        options={options}
        onChange={(key) => (key === NEW_COST ? setCreating(true) : run(`/api/bank/movements/${movement.id}/link`, { item: key }))}
      />
      {error && <p className={errorClass}>{error}</p>}
      {creating && (
        <OccasionalCostDialog
          movement={movement}
          categories={categories}
          warning={
            sameInvoice
              ? `C'è una fattura ricevuta dello stesso importo (${sameInvoice.counterparty}, ${itemLabel(sameInvoice)}): se il movimento paga lei, abbinalo a quella, altrimenti la spesa conterebbe due volte.`
              : null
          }
          onClose={() => setCreating(false)}
        />
      )}
    </div>
  );
}
