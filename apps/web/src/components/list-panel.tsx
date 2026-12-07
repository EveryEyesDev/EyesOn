import type { ReactNode } from "react";

import Icon from "./icons";

// The list panel from the design prototype (ADR-0023): overline, title and
// search at the top, the filter tabs below; then the table and, at the bottom,
// "Mostrati 1–20 di 128" with the pages. All in a single box.
export default function ListPanel({
  kicker,
  title,
  search,
  tabs,
  footer,
  empty,
  children,
}: {
  kicker: string;
  title: string;
  // The search field (SearchForm) and other controls to the right of the title.
  search?: ReactNode;
  // The filter tabs (FilterTabs).
  tabs?: ReactNode;
  // Pagination (Pager with inPanel).
  footer?: ReactNode;
  // If present, the list is empty: this is shown instead of the table.
  empty?: { title: string; text: ReactNode };
  children?: ReactNode;
}) {
  return (
    <div className="panel overflow-hidden">
      <div className="border-b border-neutral-100 p-4 sm:p-5">
        <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
          <div>
            <p className="section-kicker">{kicker}</p>
            <h2 className="section-title">{title}</h2>
          </div>
          {search && <div className="flex flex-col gap-2 sm:flex-row">{search}</div>}
        </div>
        {tabs && <div className="mt-5">{tabs}</div>}
      </div>
      {empty ? (
        <div className="py-16 text-center">
          <div className="mx-auto mb-3 flex h-10 w-10 items-center justify-center rounded-full bg-neutral-100">
            <Icon name="cerca" />
          </div>
          <p className="text-sm font-semibold">{empty.title}</p>
          <div className="mx-auto mt-1 max-w-sm text-xs text-neutral-400">{empty.text}</div>
        </div>
      ) : (
        <div className="overflow-x-auto">{children}</div>
      )}
      {!empty && footer}
    </div>
  );
}
