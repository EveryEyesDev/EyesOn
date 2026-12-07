import type { ReactNode } from "react";

import Icon from "./icons";

// Box shown when a section has no data to show yet. It always says why it is
// empty and what is needed to fill it. Look from the design prototype
// (ADR-0023): a circle with the magnifier, title, explanation.
export default function EmptyState({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="panel py-16 text-center">
      <div className="mx-auto mb-3 flex h-10 w-10 items-center justify-center rounded-full bg-neutral-100">
        <Icon name="cerca" />
      </div>
      <p className="text-sm font-semibold">{title}</p>
      <div className="mx-auto mt-1 max-w-sm text-xs text-neutral-400">{children}</div>
    </div>
  );
}
