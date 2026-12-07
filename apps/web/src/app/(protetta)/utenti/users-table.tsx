"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import PasswordConfirm from "@/components/password-confirm";
import { send } from "@/lib/api";
import { ROLE_LABELS, type Role, type User } from "@/lib/types";
import {
  errorClass,
  inputClass,
  secondaryButtonClass,
  tableClass,
  tdClass,
  thClass,
  theadClass,
  trClass,
  tableWrapClass,
} from "@/lib/ui";

type Props = { users: User[]; currentUserId: number };

export default function UsersTable({ users, currentUserId }: Props) {
  const router = useRouter();
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<number | null>(null);
  const [deleting, setDeleting] = useState<User | null>(null);

  async function deleteUser(user: User, password: string) {
    const result = await send("DELETE", `/api/users/${user.id}`, { password });
    if (!result.ok) return result.message;
    router.refresh();
    return null;
  }

  // Every action calls the backend and then reloads the table with the real
  // data, instead of updating it "by eye" in the browser.
  async function run(userId: number, method: "POST" | "PATCH", path: string, body?: unknown) {
    setBusyId(userId);
    setError("");
    const result = await send(method, path, body);
    if (result.ok) router.refresh();
    else setError(result.message);
    setBusyId(null);
  }

  function resetPassword(user: User) {
    const password = window.prompt(
      `Nuova password provvisoria per ${user.email} (almeno 12 caratteri):`,
    );
    if (password) {
      run(user.id, "POST", `/api/users/${user.id}/reset-password`, {
        temporary_password: password,
      });
    }
  }

  function reset2fa(user: User) {
    if (window.confirm(`Reimpostare la verifica in due passaggi di ${user.email}?`)) {
      run(user.id, "POST", `/api/users/${user.id}/reset-2fa`);
    }
  }

  return (
    <div className="space-y-2">
      {error && <p className={errorClass}>{error}</p>}
      <div className={tableWrapClass}>
        <table className={tableClass}>
          <thead className={theadClass}>
            <tr>
              <th className={thClass}>Nome</th>
              <th className={thClass}>Email</th>
              <th className={thClass}>Ruolo</th>
              <th className={thClass}>Stato</th>
              <th className={thClass}>Azioni</th>
            </tr>
          </thead>
          <tbody>
            {users.map((user) => {
              const isMe = user.id === currentUserId;
              const busy = busyId === user.id;
              return (
                <tr key={user.id} className={trClass}>
                  <td className={tdClass}>{user.name}</td>
                  <td className={tdClass}>{user.email}</td>
                  <td className={tdClass}>
                    {/* The admin cannot change their own role: the backend blocks it too. */}
                    <select
                      value={user.role}
                      disabled={isMe || busy}
                      aria-label={`Ruolo di ${user.email}`}
                      onChange={(event) =>
                        run(user.id, "PATCH", `/api/users/${user.id}`, {
                          role: event.target.value as Role,
                        })
                      }
                      className={`${inputClass} w-auto py-1`}
                    >
                      {(Object.keys(ROLE_LABELS) as Role[]).map((role) => (
                        <option key={role} value={role}>
                          {ROLE_LABELS[role]}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td className={tdClass}>
                    {!user.is_active
                      ? "Disattivato"
                      : user.must_change_password
                        ? "Password provvisoria"
                        : user.totp_enabled
                          ? "Attivo"
                          : "2FA da configurare"}
                  </td>
                  <td className="flex flex-wrap gap-2 py-2">
                    <button
                      type="button"
                      disabled={isMe || busy}
                      onClick={() =>
                        run(user.id, "PATCH", `/api/users/${user.id}`, {
                          is_active: !user.is_active,
                        })
                      }
                      className={secondaryButtonClass}
                    >
                      {user.is_active ? "Disattiva" : "Riattiva"}
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => resetPassword(user)}
                      className={secondaryButtonClass}
                    >
                      Reimposta password
                    </button>
                    <button
                      type="button"
                      disabled={busy || !user.totp_enabled}
                      onClick={() => reset2fa(user)}
                      className={secondaryButtonClass}
                    >
                      Reimposta 2FA
                    </button>
                    {!isMe && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => setDeleting(user)}
                        className={`${secondaryButtonClass} text-bad-ink! hover:border-bad-ink!`}
                      >
                        Elimina
                      </button>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {deleting && (
        <PasswordConfirm
          title={`Eliminare ${deleting.name}?`}
          confirmLabel="Elimina per sempre"
          onConfirm={(password) => deleteUser(deleting, password)}
          onClose={() => setDeleting(null)}
        >
          <p>
            L&apos;utente <strong className="text-neutral-950">{deleting.email}</strong> viene cancellato
            definitivamente, con i suoi accessi, dispositivi e notifiche. Non potrà più entrare.
          </p>
          <p>Le azioni che ha fatto restano nel registro, senza il suo nome.</p>
        </PasswordConfirm>
      )}
    </div>
  );
}
