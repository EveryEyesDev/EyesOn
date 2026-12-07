// Classes used in several places, with the names from the design prototype
// (ADR-0023): "panel", "primary-button", "data-table"... are defined in
// app/globals.css. Keeping them here stops fields and buttons from looking
// different from one page to the next.

export const inputClass =
  "h-10 w-full rounded-lg border border-neutral-200 bg-white px-3 text-xs font-medium text-neutral-950 " +
  "outline-none transition placeholder:text-neutral-400 focus:border-neutral-500";

export const buttonClass = "primary-button";

export const secondaryButtonClass = "secondary-button";

export const errorClass = "text-xs text-bad-ink";

export const successClass = "text-xs text-good-ink";

// A white box on the grey background.
export const cardClass = "panel p-5 sm:p-6";

// A box's "overline" (small uppercase) and its title.
export const kickerClass = "section-kicker";
export const sectionTitleClass = "section-title";

// The space between the boxes of a page.
export const stackClass = "space-y-5";

// Tables: the prototype's "data-table" inside a panel. Rows, headers and cells
// take their style from the table itself.
export const tableWrapClass = "panel overflow-x-auto";
export const tableClass = "data-table";
export const theadClass = "";
export const thClass = "";
export const tdClass = "";
export const trClass = "";

// The label above a form field.
export const labelClass = "form-field";

// Status labels: the StatusBadge component colors them.
export const badgeClass = "status";

// Changes as in the design prototype (ADR-0023): black if it improves, grey if
// it gets worse. Always with an arrow and a sign, never color alone.
export const upClass = "font-semibold text-neutral-950";
export const downClass = "font-semibold text-neutral-400";
