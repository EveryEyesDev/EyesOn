import { redirect } from "next/navigation";

import AuthShell from "@/components/auth-shell";
import { requestFromPhone } from "@/lib/device";
import { homeFor } from "@/lib/navigation";
import { getCurrentUser } from "@/lib/session";

import LoginForm from "./login-form";

export default async function LoginPage() {
  // Whoever is already logged in must not log in again.
  const user = await getCurrentUser();
  if (user) redirect(homeFor(user.role));

  return (
    <AuthShell title="Accedi al gestionale">
      {/* No QR on the phone: the phone is the one that lets the others in. */}
      <LoginForm qrLogin={!(await requestFromPhone())} />
    </AuthShell>
  );
}
