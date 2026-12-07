"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { send } from "@/lib/api";
import { useHydrated } from "@/lib/use-hydrated";
import { ROLE_LABELS, type Role } from "@/lib/types";
import { buttonClass, cardClass, errorClass, inputClass, successClass } from "@/lib/ui";

export default function CreateUserForm() {
  const router = useRouter();
  const [error, setError] = useState("");
  const [created, setCreated] = useState("");
  const [busy, setBusy] = useState(false);
  const hydrated = useHydrated();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setBusy(true);
    setError("");
    setCreated("");

    const result = await send("POST", "/api/users", {
      email: form.get("email"),
      name: form.get("name"),
      role: form.get("role"),
      temporary_password: form.get("temporary_password"),
    });
    if (result.ok) {
      setCreated(`Utente ${form.get("email")} creato. Comunicagli la password provvisoria di persona o per telefono, mai nella stessa email con l'indirizzo del gestionale.`);
      formElement.reset();
      // Reloads the page data (the table) without reloading the browser.
      router.refresh();
    } else {
      setError(result.message);
    }
    setBusy(false);
  }

  return (
    <form
      method="post"
      onSubmit={submit}
      className={`${cardClass} space-y-4`}
    >
      <h2 className="font-medium">Nuovo utente</h2>
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
          <span>Nome e cognome</span>
          <input name="name" required maxLength={100} className={inputClass} />
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
          <span>Email</span>
          <input name="email" type="email" required className={inputClass} />
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
          <span>Ruolo</span>
          <select name="role" required defaultValue="operatore" className={inputClass}>
            {(Object.keys(ROLE_LABELS) as Role[]).map((role) => (
              <option key={role} value={role}>
                {ROLE_LABELS[role]}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
          <span>Password provvisoria (almeno 12 caratteri)</span>
          <input
            name="temporary_password"
            type="text"
            autoComplete="off"
            minLength={12}
            maxLength={128}
            required
            className={inputClass}
          />
        </label>
      </div>
      {error && <p className={errorClass}>{error}</p>}
      {created && <p className={successClass}>{created}</p>}
      <button type="submit" disabled={busy || !hydrated} className={buttonClass}>
        Crea utente
      </button>
    </form>
  );
}
