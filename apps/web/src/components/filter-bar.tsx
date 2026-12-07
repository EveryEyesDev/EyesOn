import Link from "next/link";
import type { ReactNode } from "react";

import Icon from "./icons";

// The filters, with the pieces of the design prototype (ADR-0023). They are GET
// forms: the filters end up in the URL, so a search can be bookmarked or
// shared. They must never contain confidential data.

// A row of filters in a panel, for pages with several fields.
export function FilterBar({
  children,
  submitLabel = "Applica",
  keep = {},
}: {
  children: ReactNode;
  submitLabel?: string;
  // Page parameters not to lose when applying the filters (e.g. the view).
  keep?: Record<string, string>;
}) {
  return (
    <form className="panel mb-5 flex flex-wrap items-end gap-3 p-4">
      {Object.entries(keep).map(([key, value]) => (
        <input key={key} type="hidden" name={key} value={value} />
      ))}
      {children}
      <button type="submit" className="primary-button">
        {submitLabel}
      </button>
    </form>
  );
}

export function FilterField({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="form-field">
      <span>{label}</span>
      {children}
    </label>
  );
}

// The search field with the magnifier ("search-field" in the prototype). On its
// own it is a form: search runs on Enter, keeping the other filters.
export function SearchForm({
  value,
  placeholder = "Cerca…",
  keep = {},
  name = "cerca",
  list,
  className = "",
}: {
  value?: string;
  placeholder?: string;
  keep?: Record<string, string | undefined>;
  name?: string;
  // The id of a <datalist> with the suggestions (e.g. center names).
  list?: string;
  className?: string;
}) {
  return (
    <form role="search" className={className}>
      {Object.entries(keep).map(([key, v]) => (v ? <input key={key} type="hidden" name={key} value={v} /> : null))}
      <label className="search-field">
        <Icon name="cerca" size={16} />
        <input name={name} type="search" list={list} maxLength={80} defaultValue={value} placeholder={placeholder} aria-label={placeholder} />
      </label>
    </form>
  );
}

// The search field inside a FilterBar (without its own form).
export function SearchInput({ name = "cerca", defaultValue, placeholder = "Cerca…" }: { name?: string; defaultValue?: string; placeholder?: string }) {
  return (
    <span className="search-field">
      <Icon name="cerca" size={16} />
      <input name={name} type="search" maxLength={80} defaultValue={defaultValue} placeholder={placeholder} aria-label={placeholder} />
    </span>
  );
}

// Filter tabs with the count ("filter-tab" in the prototype): a click changes
// the filter. They are links, so the filter stays in the URL.
export function FilterTabs({ tabs, label }: { tabs: { href: string; label: string; count?: number; active: boolean }[]; label: string }) {
  return (
    <nav aria-label={label} className="flex flex-wrap gap-1 md:flex-nowrap md:overflow-x-auto">
      {tabs.map((tab) => (
        <Link key={tab.href} href={tab.href} aria-current={tab.active ? "page" : undefined} className={`filter-tab ${tab.active ? "active" : ""}`}>
          {tab.label}
          {tab.count !== undefined && <span>{tab.count}</span>}
        </Link>
      ))}
    </nav>
  );
}

// The prototype's filter "pills" (card view, proformas).
export function FilterPills({ pills, label }: { pills: { href: string; label: string; count?: number; active: boolean }[]; label: string }) {
  return (
    <nav aria-label={label} className="flex flex-wrap gap-2 md:flex-nowrap md:overflow-x-auto">
      {pills.map((pill) => (
        <Link key={pill.href} href={pill.href} aria-current={pill.active ? "page" : undefined} className={`filter-pill ${pill.active ? "active" : ""}`}>
          {pill.label}
          {pill.count !== undefined && <span>{pill.count}</span>}
        </Link>
      ))}
    </nav>
  );
}
