import type { CostFrequency } from "./types";

// The frequencies of recurring fixed costs (ADR-0022), with the label to show.
// In a file without "use client": both the page (server) and the form (client)
// use them. A constant exported from a "use client" file reaches the server
// page as a reference, not as a value.
export const FREQUENCIES: { value: CostFrequency; label: string }[] = [
  { value: "mensile", label: "Ogni mese" },
  { value: "bimestrale", label: "Ogni 2 mesi" },
  { value: "trimestrale", label: "Ogni 3 mesi" },
  { value: "semestrale", label: "Ogni 6 mesi" },
  { value: "annuale", label: "Ogni anno" },
];
