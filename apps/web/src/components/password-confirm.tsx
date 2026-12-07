"use client";

import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";

import { errorClass, secondaryButtonClass } from "@/lib/ui";

import PasswordInput from "./password-input";

type Props = {
  title: string;
  children: ReactNode;
  confirmLabel: string;
  // Runs the operation with the password; returns the error message or null.
  onConfirm: (password: string) => Promise<string | null>;
  onClose: () => void;
};

// Confirmation for operations that cannot be undone: what happens, in plain
// words, and the password of whoever does it.
export default function PasswordConfirm({ title, children, confirmLabel, onConfirm, onClose }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    document.addEventListener("keydown", onKey);
    document.body.classList.add("sheet-open");
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.classList.remove("sheet-open");
    };
  }, [onClose]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const password = String(new FormData(event.currentTarget).get("password") ?? "");
    setBusy(true);
    setError("");
    const message = await onConfirm(password);
    setBusy(false);
    if (message) setError(message);
    else onClose();
  }

  return createPortal(
    <div className="fixed inset-0 z-[80] flex items-center justify-center bg-black/50 p-4 backdrop-blur-[2px]" onClick={onClose}>
      <form
        method="post"
        role="dialog"
        aria-modal="true"
        aria-labelledby="conferma-titolo"
        onSubmit={submit}
        onClick={(event) => event.stopPropagation()}
        className="w-full max-w-md space-y-4 rounded-2xl border border-neutral-200/80 bg-white p-5 shadow-xl sm:p-6"
      >
        <div>
          <p className="section-kicker">Non si può annullare</p>
          <h2 id="conferma-titolo" className="section-title">
            {title}
          </h2>
        </div>
        <div className="space-y-2 text-sm text-neutral-600">{children}</div>
        <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
          <span>La tua password, per confermare</span>
          <PasswordInput name="password" autoComplete="current-password" required autoFocus />
        </label>
        {error && <p className={errorClass}>{error}</p>}
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" onClick={onClose} className={secondaryButtonClass}>
            Annulla
          </button>
          <button
            type="submit"
            disabled={busy}
            className="flex h-10 items-center justify-center rounded-lg bg-bad-ink px-4 text-xs font-semibold text-white transition-colors hover:bg-red-800 disabled:opacity-40"
          >
            {busy ? "Attendi…" : confirmLabel}
          </button>
        </div>
      </form>
    </div>,
    document.body,
  );
}
