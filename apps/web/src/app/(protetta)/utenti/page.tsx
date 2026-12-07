import PageHeader from "@/components/page-header";
import { backendGet, requireUser } from "@/lib/session";
import type { User } from "@/lib/types";

import CreateUserForm from "./create-user-form";
import UsersTable from "./users-table";

export default async function UsersPage() {
  const admin = await requireUser({ roles: ["admin"] });
  const users = (await backendGet<User[]>("/api/users")) ?? [];

  return (
    <section className="space-y-8">
      <PageHeader eyebrow="Amministrazione" title="Utenti" description="Chi può accedere al gestionale e con quale ruolo." />
      <CreateUserForm />
      <UsersTable users={users} currentUserId={admin.id} />
    </section>
  );
}
