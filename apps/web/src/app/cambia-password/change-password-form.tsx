"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { send } from "@/lib/api";
import { useHydrated } from "@/lib/use-hydrated";
import PasswordInput from "@/components/password-input";
import { buttonClass, errorClass } from "@/lib/ui";

export default function ChangePasswordForm() {
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const hydrated = useHydrated();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    if (form.get("new_password") !== form.get("confirm_password")) {
      setError("Le due password nuove non coincidono");
      return;
    }
    setBusy(true);
    setError("");
    const result = await send("POST", "/api/auth/password", {
      current_password: form.get("current_password"),
      new_password: form.get("new_password"),
    });
    if (result.ok) {
      router.replace("/");
      router.refresh();
      return;
    }
    setError(result.message);
    setBusy(false);
  }

  return (
    <form method="post" onSubmit={submit} className="space-y-4">
      <label className="block flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
        <span>Password attuale</span>
        <PasswordInput name="current_password" autoComplete="current-password" required />
      </label>
      <label className="block flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
        <span>Nuova password (almeno 12 caratteri)</span>
        <PasswordInput name="new_password" autoComplete="new-password" minLength={12} maxLength={128} required />
      </label>
      <label className="block flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
        <span>Ripeti la nuova password</span>
        <PasswordInput name="confirm_password" autoComplete="new-password" required />
      </label>
      {error && <p className={errorClass}>{error}</p>}
      <button type="submit" disabled={busy || !hydrated} className={`${buttonClass} w-full`}>
        Salva
      </button>
    </form>
  );
}
