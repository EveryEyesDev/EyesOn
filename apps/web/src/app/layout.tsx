import type { Metadata, Viewport } from "next";
import { connection } from "next/server";
// DM Sans, the typeface of the design, served by our own server (ADR-0023).
import "@fontsource-variable/dm-sans";
import "./globals.css";

export const metadata: Metadata = {
  title: "EyesOn",
  // It is an internal tool: it must not show up in search engines.
  robots: { index: false, follow: false },
  // iPhone: installed on the Home screen it opens full screen (ADR-0002).
  appleWebApp: { capable: true, title: "EyesOn", statusBarStyle: "black" },
};

// Color of the browser bar and of the installed app: the app's black.
export const viewport: Viewport = { themeColor: "#0d0d0d" };

export default async function RootLayout({ children }: LayoutProps<"/">) {
  // Every page is rendered at request time, never ahead of time: the CSP nonce
  // changes on every request and a page prepared during the build would not
  // have it. For an app behind login nothing is lost, since the data is
  // different for every user anyway.
  await connection();

  return (
    <html lang="it" className="h-full antialiased">
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
