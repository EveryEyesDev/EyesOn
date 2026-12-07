import type { ReactNode } from "react";

// The icons: the same as in the design prototype (ADR-0023), simple SVG strokes
// in the text color (currentColor). No libraries.

const PATHS = {
  dashboard: (
    <>
      <rect x="3" y="3" width="7" height="7" rx="1" />
      <rect x="14" y="3" width="7" height="7" rx="1" />
      <rect x="3" y="14" width="7" height="7" rx="1" />
      <rect x="14" y="14" width="7" height="7" rx="1" />
    </>
  ),
  proiezioni: (
    <>
      <path d="M3 17l6-6 4 4 8-9" />
      <path d="M16 6h5v5" />
    </>
  ),
  margine: (
    <>
      <path d="M4 19V9" />
      <path d="M10 19V5" />
      <path d="M16 19v-7" />
      <path d="M22 19H2" />
    </>
  ),
  centri: (
    <>
      <path d="M3 9l2-5h14l2 5" />
      <path d="M5 13v7h14v-7" />
      <path d="M9 20v-5h6v5" />
      <path d="M3 9a3 3 0 006 0 3 3 0 006 0 3 3 0 006 0" />
    </>
  ),
  postazioni: (
    <>
      <path d="M4 21V5l8-3 8 3v16" />
      <path d="M9 21v-4h6v4M8 8h2M14 8h2M8 12h2M14 12h2" />
    </>
  ),
  contratti: (
    <>
      <path d="M6 3h8l4 4v14H6z" />
      <path d="M14 3v5h5" />
      <path d="M9 13h6M9 17h6" />
    </>
  ),
  spot: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5l3 2" />
    </>
  ),
  fatture: (
    <>
      <path d="M5 3h14v18l-3-2-2 2-2-2-2 2-2-2-3 2z" />
      <path d="M9 8h6M9 12h6" />
    </>
  ),
  proforma: (
    <>
      <path d="M6 3h12v18l-3-2-3 2-3-2-3 2z" />
      <path d="M9 8h6M9 12h3" />
    </>
  ),
  banca: (
    <>
      <path d="M3 6h16v14H3z" />
      <path d="M3 8V5h14" />
      <path d="M15 12h6v5h-6z" />
    </>
  ),
  configurazioni: (
    <>
      <circle cx="12" cy="12" r="3" />
      <path d="M19 14.5l2 1.5-2 3-2.2-1a8 8 0 01-2.3 1.3L14 22h-4l-.5-2.7A8 8 0 017.2 18L5 19l-2-3 2-1.5a8 8 0 010-3L3 10l2-3 2.2 1a8 8 0 012.3-1.3L10 4h4l.5 2.7A8 8 0 0116.8 8L19 7l2 3-2 1.5a8 8 0 010 3z" />
    </>
  ),
  utenti: (
    <>
      <circle cx="9" cy="8" r="3" />
      <path d="M3 20c0-4 2-6 6-6s6 2 6 6" />
      <path d="M16 5a3 3 0 010 6M17 14c3 0 4 2 4 5" />
    </>
  ),
  etichetta: <path d="M3 12V4h8l10 10-8 8zM7.5 8.5h.01" />,
  collega: <path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1" />,
  cartella: <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />,
  presa: <path d="M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4" />,
  elenco: <path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01" />,
  posta: <path d="M3 6h18v12H3zM3 7l9 6 9-6" />,
  calendario: (
    <>
      <rect x="3" y="5" width="18" height="16" rx="2" />
      <path d="M7 3v4M17 3v4M3 10h18" />
    </>
  ),
  chiave: (
    <>
      <circle cx="8" cy="15" r="4" />
      <path d="M11 12l9-9M17 6l3 3" />
    </>
  ),
  esci: <path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10" />,
  cerca: (
    <>
      <circle cx="11" cy="11" r="7" />
      <path d="M20 20l-4-4" />
    </>
  ),
  filtro: <path d="M4 6h16M7 12h10M10 18h4" />,
  piu: <path d="M12 5v14M5 12h14" />,
  freccia: <path d="M5 12h14M15 8l4 4-4 4" />,
  destra: <path d="M9 18l6-6-6-6" />,
  giu: <path d="m6 9 6 6 6-6" />,
  menu: <path d="M4 7h16M4 12h16M4 17h16" />,
  chiudi: <path d="M6 6l12 12M18 6L6 18" />,
  spunta: <path d="M5 12.5l4.5 4.5L19 7.5" />,
  campanella: (
    <>
      <path d="M6 9a6 6 0 1 1 12 0c0 6 2.5 7.5 2.5 7.5h-17S6 15 6 9" />
      <path d="M10.3 20a1.9 1.9 0 0 0 3.4 0" />
    </>
  ),
  dispositivi: (
    <>
      <rect x="2" y="4" width="14" height="10" rx="1.5" />
      <path d="M6 18h6" />
      <rect x="17" y="8" width="5" height="12" rx="1" />
    </>
  ),
  qr: (
    <>
      <rect x="3" y="3" width="7" height="7" rx="1" />
      <rect x="14" y="3" width="7" height="7" rx="1" />
      <rect x="3" y="14" width="7" height="7" rx="1" />
      <path d="M14 14h3v3h-3zM20 14v.01M14 20h.01M17 20h4v-3" />
    </>
  ),
  info: <path d="M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 16v-4M12 8h.01" />,
  // A receipt: fixed costs.
  costi: <path d="M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6M9 16h3" />,
  // A checklist: reminders.
  promemoria: <path d="M4 6.5l1.5 1.5L8 5.5M4 12.5 5.5 14 8 11.5M4 18.5 5.5 20 8 17.5M11 7h9M11 13h9M11 19h9" />,
  matita: <path d="M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4" />,
  cestino: <path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" />,
  occhio: (
    <>
      <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" />
      <circle cx="12" cy="12" r="3" />
    </>
  ),
  "occhio-chiuso": (
    <>
      <path d="M10.6 5.1A10.6 10.6 0 0 1 12 5c6.4 0 10 7 10 7a17.6 17.6 0 0 1-2.2 3.1M6.6 6.6C3.9 8.4 2 12 2 12s3.6 7 10 7a10 10 0 0 0 5.4-1.6" />
      <path d="M9.9 9.9a3 3 0 0 0 4.2 4.2M3 3l18 18" />
    </>
  ),
} satisfies Record<string, ReactNode>;

export type IconName = keyof typeof PATHS;

export default function Icon({ name, size = 18, className = "" }: { name: IconName; size?: number; className?: string }) {
  return (
    <svg
      aria-hidden="true"
      className={className}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {PATHS[name]}
    </svg>
  );
}
