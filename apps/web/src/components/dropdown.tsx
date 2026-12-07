"use client";

// The filter dropdown (ADR-0023): instead of the browser's <select>, which
// opens a raw list that looks different on every system. The whole button is
// clickable; the list is a panel like the others in the app, with the chosen
// item ticked.
//
// Accessibility (the W3C "listbox" pattern): the button says it opens a list
// and whether it is open; up and down arrows to move, Enter or space to choose,
// Esc to close, Home and End for the first and last item. With name the value
// also goes into forms, like the <select> did.
//
// On the phone the list does not open under the button but as a panel that
// slides up from the bottom, above everything, with the title and a dark
// backdrop: inside a card or a scrolling dialog the list under the button ended
// up cut off. The panel sits at the end of the page (portal), outside cards and
// dialogs, so nothing can cut it.
import { type KeyboardEvent, type ReactNode, useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";

import { usePhone } from "@/lib/use-phone";

import Icon from "./icons";

export type DropdownOption = { value: string; label: string };

type Props = {
  // The grey word before the value: "Anno", "Periodo", "Importa".
  label: string;
  value: string;
  options: DropdownOption[];
  onChange: (value: string) => void;
  name?: string;
  ariaLabel?: string;
  // The panel opens right-aligned (for controls at the end of a row).
  alignRight?: boolean;
  // The text when there is no choice yet ("un proforma…").
  placeholder?: string;
};

export default function Dropdown({ label, value, options, onChange, name, ariaLabel, alignRight = false, placeholder }: Props) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const id = useId();
  const phone = usePhone();
  const selected = options.find((option) => option.value === value);

  // A click outside the menu closes it. On the phone the panel is not inside
  // root (it is at the end of the page): the dark backdrop closes it.
  useEffect(() => {
    if (!open || phone) return;
    function outside(event: MouseEvent) {
      if (root.current && !root.current.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", outside);
    return () => document.removeEventListener("mousedown", outside);
  }, [open, phone]);

  // On the phone, with the panel open, the page below stays still.
  useEffect(() => {
    if (!open || !phone) return;
    document.body.classList.add("dropdown-open");
    return () => document.body.classList.remove("dropdown-open");
  }, [open, phone]);

  // When open, the active item stays visible even in long lists.
  useEffect(() => {
    if (!open) return;
    list.current?.focus();
    list.current?.querySelector<HTMLElement>(`[data-index="${active}"]`)?.scrollIntoView({ block: "nearest" });
  }, [open, active]);

  function show() {
    setActive(Math.max(0, options.findIndex((option) => option.value === value)));
    setOpen(true);
  }

  function choose(index: number) {
    const option = options[index];
    setOpen(false);
    button.current?.focus();
    if (option && option.value !== value) onChange(option.value);
  }

  function onButtonKey(event: KeyboardEvent<HTMLButtonElement>) {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      show();
    }
  }

  function onListKey(event: KeyboardEvent<HTMLUListElement>) {
    const last = options.length - 1;
    const moves: Record<string, () => void> = {
      ArrowDown: () => setActive((i) => Math.min(last, i + 1)),
      ArrowUp: () => setActive((i) => Math.max(0, i - 1)),
      Home: () => setActive(0),
      End: () => setActive(last),
      Enter: () => choose(active),
      " ": () => choose(active),
      Escape: () => {
        setOpen(false);
        button.current?.focus();
      },
      Tab: () => setOpen(false),
    };
    const move = moves[event.key];
    if (!move) return;
    if (event.key !== "Tab") event.preventDefault();
    move();
  }

  const listbox = (
    <ul
      ref={list}
      id={id}
      role="listbox"
      tabIndex={-1}
      aria-label={ariaLabel ?? label}
      aria-activedescendant={`${id}-${active}`}
      onKeyDown={onListKey}
      className="dropdown-list"
    >
      {options.length === 0 && <li className="dropdown-option cursor-default text-neutral-400">Nessuna voce</li>}
      {options.map((option, index) => {
        const isSelected = option.value === value;
        return (
          <li
            key={option.value}
            id={`${id}-${index}`}
            data-index={index}
            role="option"
            aria-selected={isSelected}
            onMouseEnter={() => setActive(index)}
            onClick={() => choose(index)}
            className={`dropdown-option ${index === active ? "bg-neutral-100" : ""} ${isSelected ? "font-semibold text-neutral-950" : "text-neutral-600"}`}
          >
            {option.label}
            {isSelected && <Icon name="spunta" size={14} />}
          </li>
        );
      })}
    </ul>
  );

  let panel: ReactNode = null;
  if (open && phone) {
    panel = createPortal(
      <>
        <div className="dropdown-backdrop" aria-hidden="true" onClick={() => setOpen(false)} />
        <div className="dropdown-sheet">
          <div className="flex items-center justify-between gap-3 px-2 pb-2">
            <p className="section-kicker mb-0!">{ariaLabel ?? label}</p>
            <button
              type="button"
              onClick={() => {
                setOpen(false);
                button.current?.focus();
              }}
              aria-label="Chiudi l'elenco"
              className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100"
            >
              <Icon name="chiudi" size={16} />
            </button>
          </div>
          {listbox}
        </div>
      </>,
      document.body,
    );
  } else if (open) {
    panel = <div className={`dropdown-panel ${alignRight ? "right-0" : "left-0"}`}>{listbox}</div>;
  }

  return (
    <div ref={root} className="relative">
      {name && <input type="hidden" name={name} value={value} />}
      <button
        ref={button}
        type="button"
        className="select-control cursor-pointer hover:border-neutral-300"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        aria-label={ariaLabel ? `${ariaLabel}: ${selected?.label ?? placeholder ?? value}` : undefined}
        onClick={() => (open ? setOpen(false) : show())}
        onKeyDown={onButtonKey}
      >
        <span className="text-neutral-400">{label}</span>
        <span className={selected ? "font-semibold text-neutral-900" : "text-neutral-500"}>{selected?.label ?? placeholder ?? value}</span>
        <Icon name="giu" size={12} className={`text-neutral-500 transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {panel}
    </div>
  );
}

// The years in the menus: from 2020, the first year of data, to next year.
export function yearOptions(): DropdownOption[] {
  const last = new Date().getFullYear() + 1;
  return Array.from({ length: last - 2020 + 1 }, (_, i) => {
    const year = String(last - i);
    return { value: year, label: year };
  });
}
