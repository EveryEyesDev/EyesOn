"use client";

// Two-step login (ADR-0003): first email and password, then the authenticator
// app code. On the first login, before the code, you scan the QR to set up the
// app. With two-factor authentication switched off on the backend the login
// answers "done" and you are in right away.

import { useRouter } from "next/navigation";
import { useCallback, useState, type FormEvent } from "react";

import { send } from "@/lib/api";
import { useHydrated } from "@/lib/use-hydrated";
import { buttonClass, errorClass, inputClass, secondaryButtonClass } from "@/lib/ui";

import Icon from "@/components/icons";
import PasswordInput from "@/components/password-input";

import QrLogin from "./qr-login";

type Step =
  | { name: "credentials" }
  | { name: "setup"; qrCode: string; secret: string }
  | { name: "verify" }
  // Instead of the code, the QR to scan with the phone (ADR-0003).
  | { name: "qr" };

export default function LoginForm({ qrLogin }: { qrLogin: boolean }) {
  const router = useRouter();
  const [step, setStep] = useState<Step>({ name: "credentials" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  // "Ricorda questo dispositivo", chosen together with the password and also
  // sent with the code when two-factor authentication is on.
  const [remember, setRemember] = useState(false);
  const hydrated = useHydrated();

  async function submitCredentials(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");

    const login = await send<{ next_step: "setup_2fa" | "verify_2fa" | "done" }>("POST", "/api/auth/login", {
      email: form.get("email"),
      password: form.get("password"),
      remember,
    });
    if (!login.ok) {
      setError(login.message);
    } else if (login.data.next_step === "done") {
      enter();
      return;
    } else if (login.data.next_step === "verify_2fa") {
      setStep({ name: "verify" });
    } else {
      const setup = await send<{ qr_code: string; secret: string }>("POST", "/api/auth/2fa/setup");
      if (setup.ok) setStep({ name: "setup", qrCode: setup.data.qr_code, secret: setup.data.secret });
      else setError(setup.message);
    }
    setBusy(false);
  }

  // replace and not push: the "back" button does not return to the login.
  const enter = useCallback(() => {
    router.replace("/");
    router.refresh();
  }, [router]);

  const restart = useCallback((message: string) => {
    setError(message);
    setStep({ name: "credentials" });
  }, []);

  async function submitCode(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");

    const path = step.name === "setup" ? "/api/auth/2fa/enable" : "/api/auth/2fa/verify";
    const result = await send("POST", path, { code: form.get("code"), remember });
    if (result.ok) {
      enter();
      return;
    }
    setError(result.message);
    // 401 without "Codice non valido" means the 5 minutes to enter the code are
    // over: start again from the password.
    if (result.status === 401 && result.message !== "Codice non valido") {
      setStep({ name: "credentials" });
    }
    setBusy(false);
  }

  // method="post" and the button disabled until the page is ready: a form with
  // a password must never be able to go out as GET, which would put the
  // password in the URL (and so in the history and the logs).
  if (step.name === "credentials") {
    return (
      <form method="post" onSubmit={submitCredentials} className="space-y-4">
        <label className="block flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
          <span>Email</span>
          <input name="email" type="email" autoComplete="username" required className={inputClass} />
        </label>
        <label className="block flex flex-col gap-1.5 text-sm font-medium text-neutral-700">
          <span>Password</span>
          <PasswordInput name="password" autoComplete="current-password" required />
        </label>
        {/* On a personal device you stay logged in for 30 days (7 if unused);
            unlink it whenever you like from the Devices page. */}
        <label className="flex items-start gap-2 text-sm text-neutral-700">
          <input
            type="checkbox"
            name="remember"
            checked={remember}
            onChange={(event) => setRemember(event.target.checked)}
            className="mt-0.5 h-4 w-4 accent-neutral-950"
          />
          <span>
            Ricorda questo dispositivo per 30 giorni
            <span className="block text-xs text-neutral-500">Solo su un telefono o un computer tuoi, non condivisi.</span>
          </span>
        </label>
        {error && <p className={errorClass}>{error}</p>}
        <button type="submit" disabled={busy || !hydrated} className={`${buttonClass} w-full`}>
          Accedi
        </button>
      </form>
    );
  }

  if (step.name === "qr") {
    return (
      <div className="space-y-4">
        <QrLogin onDone={enter} onRestart={restart} />
        <button type="button" onClick={() => setStep({ name: "verify" })} className={`${secondaryButtonClass} w-full`}>
          Usa il codice a 6 cifre
        </button>
      </div>
    );
  }

  return (
    <form method="post" onSubmit={submitCode} className="space-y-4">
      {step.name === "setup" ? (
        <div className="space-y-3 text-sm">
          <p>
            Primo accesso: attiva la verifica in due passaggi. Inquadra il codice con
            un&apos;app di autenticazione (Google Authenticator, Microsoft Authenticator…) e
            scrivi qui il codice a 6 cifre che ti mostra.
          </p>
          {/* A data: image generated by the backend: no need for next/image,
              there is nothing to optimise or download. */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={step.qrCode} alt="QR code per l'app di autenticazione" className="mx-auto" />
          <p className="text-xs text-neutral-500">
            Non riesci a inquadrarlo? Inserisci a mano questa chiave:{" "}
            <code className="break-all">{step.secret}</code>
          </p>
        </div>
      ) : (
        <p className="text-sm">Scrivi il codice a 6 cifre della tua app di autenticazione.</p>
      )}
      <input
        name="code"
        inputMode="numeric"
        autoComplete="one-time-code"
        pattern="\d{6}"
        maxLength={6}
        required
        autoFocus
        aria-label="Codice a 6 cifre"
        className={`${inputClass} text-center tracking-[0.5em]`}
      />
      {error && <p className={errorClass}>{error}</p>}
      <button type="submit" disabled={busy || !hydrated} className={`${buttonClass} w-full`}>
        Conferma
      </button>
      {step.name === "verify" && qrLogin && (
        <button
          type="button"
          disabled={!hydrated}
          onClick={() => {
            setError("");
            setStep({ name: "qr" });
          }}
          className={`${secondaryButtonClass} w-full`}
        >
          <Icon name="qr" size={15} />
          Entra con il telefono (QR)
        </button>
      )}
    </form>
  );
}
