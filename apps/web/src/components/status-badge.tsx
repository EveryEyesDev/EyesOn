import type { ReactNode } from "react";

// The status label from the design prototype (ADR-0023): a small pill with a
// dot. Black = done or primary, grey = waiting or secondary, outline = to look
// at.
const TONES = {
  dark: "status-dark",
  muted: "status-muted",
  outline: "status-outline",
} as const;

export type Tone = keyof typeof TONES;

export default function StatusBadge({ tone = "muted", children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span className={`status ${TONES[tone]}`}>
      <i />
      {children}
    </span>
  );
}
