import type { OpenItem } from "./types";

const KIND_LABELS: Record<OpenItem["kind"], string> = { fattura: "Fattura", spesa: "Spesa", proforma: "Proforma" };

// "Fattura n. 12/A": what an item to collect or to pay is (ADR-0009). Here and
// not in the component: both the pages (server) and the matching menu (browser)
// need it.
export function itemLabel(item: Pick<OpenItem, "kind" | "number">): string {
  return `${KIND_LABELS[item.kind]}${item.number ? ` n. ${item.number}` : ""}`;
}
