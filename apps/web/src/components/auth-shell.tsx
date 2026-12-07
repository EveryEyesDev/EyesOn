import type { ReactNode } from "react";

import Logo from "./logo";

// The "shell" of the pages outside the app (login, password change): a black
// panel with the logo, the form on white. On the phone the black panel becomes
// a band at the top.
export default function AuthShell({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <div className="flex items-center justify-center bg-black px-8 py-10 md:w-1/2">
        <Logo width={320} />
      </div>
      <main className="flex flex-1 items-center justify-center p-6">
        <div className="w-full max-w-sm space-y-6">
          <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
          {children}
        </div>
      </main>
    </div>
  );
}
