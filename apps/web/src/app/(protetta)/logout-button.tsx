"use client";

import { useRouter } from "next/navigation";

import Icon from "@/components/icons";
import { send } from "@/lib/api";
import { unsubscribe } from "@/lib/push";

export default function LogoutButton() {
  const router = useRouter();

  async function logout() {
    // Notifications first, while the session is still valid: on a shared PC
    // they must not reach whoever logs in next. If it fails, logout goes on
    // anyway.
    await unsubscribe().catch(() => undefined);
    await send("POST", "/api/auth/logout");
    router.replace("/login");
    router.refresh();
  }

  return (
    <button type="button" onClick={logout} className="nav-item h-8! px-2! text-xs">
      <Icon name="esci" size={15} />
      <span>Esci</span>
    </button>
  );
}
