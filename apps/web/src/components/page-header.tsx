import type { ReactNode } from "react";

type Props = {
  title: string;
  // The small uppercase overline (e.g. "Amministrazione").
  eyebrow?: string;
  description?: string;
  // To the right of the title: the year picker and the buttons (e.g. "Nuovo
  // contratto").
  actions?: ReactNode;
  // On the phone without the description line: the content moves up.
  compactOnPhone?: boolean;
};

// The page header, as in the design prototype (ADR-0023): overline, large
// title, a line that says what the page is for, actions on the right.
export default function PageHeader({ title, eyebrow, description, actions, compactOnPhone = false }: Props) {
  return (
    <div className={compactOnPhone ? "mb-2 md:mb-7" : "mb-7"}>
      <div className="flex flex-col justify-between gap-4 xl:flex-row xl:items-end">
        <div className="min-w-0">
          {eyebrow && <p className="mb-2 text-[11px] font-semibold tracking-[.14em] text-neutral-400 uppercase">{eyebrow}</p>}
          <h1 className="text-[28px] font-semibold tracking-[-.04em] text-neutral-950 sm:text-[34px]">{title}</h1>
          {description && <p className={`mt-1 max-w-3xl text-sm text-neutral-500 ${compactOnPhone ? "max-md:hidden" : ""}`}>{description}</p>}
        </div>
        {/* items-start: the import has a status line below it, the other
            controls stay aligned at the top with it. */}
        {actions && <div className={`flex flex-wrap items-start gap-2 ${compactOnPhone ? "max-md:hidden" : ""}`}>{actions}</div>}
      </div>
    </div>
  );
}
