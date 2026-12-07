// Who the logged-in user is, read by the Next.js server. "server-only": if this
// file were ever imported by mistake into a component that runs in the browser,
// the build stops.
import "server-only";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { cache } from "react";

import type { Role, User } from "./types";

// Server-to-server call to the backend. The browser does not see this request:
// we pass on to the backend the session cookie the browser sent to Next.js.
export async function backendGet<T>(path: string): Promise<T | null> {
  const cookieStore = await cookies();
  const response = await fetch(`${process.env.BACKEND_URL}${path}`, {
    headers: { cookie: cookieStore.toString() },
    cache: "no-store",
  });
  return response.ok ? ((await response.json()) as T) : null;
}

// cache(): in the same request layout and page both ask for the user, but only
// one call goes to the backend.
export const getCurrentUser = cache(() => backendGet<User>("/api/auth/me"));

type Requirements = {
  roles?: Role[];
  // Only the password change page can be reached with a temporary password.
  allowPasswordChange?: boolean;
};

// Call it at the top of every protected page. The backend checks permissions on
// every API anyway: this only avoids showing pages that cannot be used.
export async function requireUser({ roles, allowPasswordChange }: Requirements = {}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");
  if (user.must_change_password && !allowPasswordChange) redirect("/cambia-password");
  if (roles && !roles.includes(user.role)) redirect("/");
  return user;
}
