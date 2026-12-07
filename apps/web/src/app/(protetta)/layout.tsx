// A folder name in parentheses does not appear in the URL: "(protetta)" groups
// the pages that need a login without adding "/protetta" to the URLs. It is a
// route group behind the auth check in this layout.

import type { ReactNode } from "react";

import { menuFor } from "@/lib/navigation";
import { requireUser } from "@/lib/session";
import { ROLE_LABELS } from "@/lib/types";

import Shell from "./shell";

export default async function ProtectedLayout({ children }: { children: ReactNode }) {
  const user = await requireUser();
  return (
    <Shell menu={menuFor(user.role)} userName={user.name} roleLabel={ROLE_LABELS[user.role]}>
      {children}
    </Shell>
  );
}
