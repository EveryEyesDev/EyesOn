import type { IconName } from "@/components/icons";

import type { Role } from "./types";

export type Section = {
  href: string;
  label: string;
  icon: IconName;
  // Who sees the menu item. Pages still check the role on their own
  // (requireUser) and the backend checks it again on every API.
  roles: Role[];
};

// A menu group with its heading (Configurazioni, Amministrazione).
export type Group = { label: string; items: Section[] };

export type Menu = { main: Section[]; groups: Group[] };

const STAFF: Role[] = ["admin", "amministrazione"];
const EVERYONE: Role[] = ["admin", "amministrazione", "operatore"];
const ADMIN: Role[] = ["admin"];

// The app's sections, in the menu order of the design prototype (ADR-0004,
// ADR-0023): Dashboard, Projections and Margin at the top, all at the same
// level.
const MAIN: Section[] = [
  { href: "/", label: "Dashboard", icon: "dashboard", roles: STAFF },
  { href: "/promemoria", label: "Promemoria", icon: "promemoria", roles: EVERYONE },
  { href: "/proiezioni", label: "Proiezioni", icon: "proiezioni", roles: STAFF },
  { href: "/margini", label: "Margine", icon: "margine", roles: STAFF },
  { href: "/costi-fissi", label: "Costi fissi", icon: "costi", roles: STAFF },
  { href: "/centri", label: "Centri commerciali", icon: "centri", roles: STAFF },
  { href: "/postazioni", label: "Postazioni", icon: "postazioni", roles: STAFF },
  { href: "/contratti", label: "Contratti", icon: "contratti", roles: STAFF },
  { href: "/spot", label: "Spot e mercatini", icon: "spot", roles: EVERYONE },
  { href: "/fatturazione", label: "Fatturazione", icon: "fatture", roles: STAFF },
  { href: "/proforma", label: "Proforma", icon: "proforma", roles: STAFF },
  { href: "/estratto-conto", label: "Estratto conto", icon: "banca", roles: STAFF },
  { href: "/solleciti", label: "Solleciti", icon: "posta", roles: STAFF },
];

// Pages you use once and that then work on their own live under Configurazioni.
const GROUPS: Group[] = [
  {
    label: "Configurazioni",
    items: [
      { href: "/merceologie", label: "Merceologie", icon: "etichetta", roles: STAFF },
      { href: "/attribuzione", label: "Da associare", icon: "collega", roles: STAFF },
      { href: "/categorie", label: "Categorie FIC", icon: "cartella", roles: STAFF },
    ],
  },
  {
    label: "Amministrazione",
    items: [
      { href: "/integrazioni", label: "Integrazioni", icon: "presa", roles: ADMIN },
      { href: "/utenti", label: "Utenti", icon: "utenti", roles: ADMIN },
      { href: "/registro", label: "Registro azioni", icon: "elenco", roles: ADMIN },
    ],
  },
];

export function menuFor(role: Role): Menu {
  const main = MAIN.filter((section) => section.roles.includes(role));
  const groups = GROUPS.map((group) => ({
    ...group,
    items: group.items.filter((item) => item.roles.includes(role)),
  })).filter((group) => group.items.length > 0);
  return { main, groups };
}

// The first page after login: the operator role only sees the spots.
export function homeFor(role: Role): string {
  return role === "operatore" ? "/spot" : "/";
}
