"use client";

// Lists on the phone (ADR-0023). Below 768 px the ".data-table" tables become
// cards: only the first two columns show (plus those with the "m-show" class),
// no horizontal scrolling. Tapping a card opens the row in a card centered on
// the screen with every column, each with its title, as tiles.
//
// It applies to every table without touching the pages: this component sits in
// the app frame and listens for taps on the rows. The panel is the row itself,
// moved with CSS (position: fixed): the buttons and menus it holds keep
// working. It adds and removes no nodes from the tables, which belong to React;
// it only writes the data-label (the column title) and data-wide (full-width
// tile) attributes on the cells of the open row.
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import Icon from "./icons";

const MOBILE = "(max-width: 767px)";
// A tap on these elements does their job, it does not open the row.
const INTERACTIVE = "a, button, input, select, textarea, label, [role='listbox'], [role='option'], [contenteditable='true']";
// A tile takes the full width if it holds controls or a long text.
const CONTROLS = "button, input, select, textarea, [role='listbox']";
const LONG_TEXT = 24;

export default function MobileRows() {
  const pathname = usePathname();
  const [row, setRow] = useState<HTMLTableRowElement | null>(null);
  const closeButton = useRef<HTMLButtonElement>(null);

  const [shownPath, setShownPath] = useState(pathname);
  const close = useCallback(() => setRow(null), []);

  // Changing page closes the panel (during render, as React recommends, not in
  // an effect).
  if (pathname !== shownPath) {
    setShownPath(pathname);
    setRow(null);
  }

  // The open panel: a class on the row, the page below stays still.
  useEffect(() => {
    if (!row) return;
    row.classList.add("is-open");
    document.body.classList.add("sheet-open");
    return () => {
      row.classList.remove("is-open");
      document.body.classList.remove("sheet-open");
    };
  }, [row]);

  useEffect(() => {
    function onClick(event: MouseEvent) {
      if (!window.matchMedia(MOBILE).matches) return;
      const target = event.target as Element;
      if (target.closest(INTERACTIVE)) return;
      const tr = target.closest<HTMLTableRowElement>(".data-table tbody tr");
      // Rows with a single cell (e.g. "Nessun risultato") do not open.
      if (!tr || tr.cells.length < 2 || tr.classList.contains("is-open")) return;
      label(tr);
      setRow(tr);
    }
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") close();
    }
    document.addEventListener("click", onClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("click", onClick);
      document.removeEventListener("keydown", onKey);
    };
  }, [close]);

  // The X in the corner of the card: the card is centered and as tall as its
  // content, so the position is recomputed when its size changes.
  useEffect(() => {
    const button = closeButton.current;
    if (!row || !button) return;
    function place() {
      const box = row!.getBoundingClientRect();
      button!.style.top = `${box.top + 10}px`;
      button!.style.right = `${window.innerWidth - box.right + 10}px`;
    }
    place();
    const observer = new ResizeObserver(place);
    observer.observe(row);
    window.addEventListener("resize", place);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", place);
    };
  }, [row]);

  // After an action the page reloads and the row may disappear: it closes.
  useEffect(() => {
    if (!row) return;
    const timer = setInterval(() => {
      if (!row.isConnected) close();
    }, 500);
    return () => clearInterval(timer);
  }, [row, close]);

  if (!row) return null;
  return (
    <>
      <div className="sheet-backdrop" onClick={close} aria-hidden="true" />
      <button ref={closeButton} type="button" onClick={close} className="sheet-close" aria-label="Chiudi i dettagli">
        <Icon name="chiudi" size={16} />
      </button>
    </>
  );
}

// Each column's title on its cell, for the panel (td::before), and the
// full-width tiles.
function label(tr: HTMLTableRowElement) {
  const headers = tr.closest("table")?.tHead?.rows[0]?.cells;
  Array.from(tr.cells).forEach((cell, index) => {
    const text = headerText(headers?.[index]);
    if (text) cell.dataset.label = text;
    const wide = cell.querySelector(CONTROLS) !== null || (cell.textContent?.trim().length ?? 0) > LONG_TEXT;
    if (wide) cell.dataset.wide = "";
    else delete cell.dataset.wide;
  });
}

// The column title without the "i" tooltip (Hint): its text lives inside the
// header and ended up glued to the title ("PAGATO AL CENTROQUANTO È STATO
// PAGATO…"). A copy without the tooltips is read instead.
function headerText(header: HTMLTableCellElement | undefined): string | undefined {
  if (!header) return undefined;
  const copy = header.cloneNode(true) as HTMLElement;
  copy.querySelectorAll("[role='tooltip']").forEach((tip) => tip.remove());
  return copy.textContent?.replace(/\s+/g, " ").trim() || undefined;
}
