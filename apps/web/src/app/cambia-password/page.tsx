import Link from "next/link";

import AuthShell from "@/components/auth-shell";
import { requireUser } from "@/lib/session";

import ChangePasswordForm from "./change-password-form";

// Outside the (protetta) group on purpose: whoever has a temporary password is
// sent here by the protected layout; if the page were inside that group, the
// layout would send them back here forever.
export default async function ChangePasswordPage() {
  const user = await requireUser({ allowPasswordChange: true });

  return (
    <AuthShell title="Cambia password">
      {user.must_change_password && (
        <p className="text-sm">Stai usando una password provvisoria: scegline una tua per continuare.</p>
      )}
      <ChangePasswordForm />
      {!user.must_change_password && (
        <Link href="/" className="block text-sm underline-offset-4 hover:underline">
          Torna al gestionale
        </Link>
      )}
    </AuthShell>
  );
}
