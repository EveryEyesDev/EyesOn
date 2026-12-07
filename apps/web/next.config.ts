import type { NextConfig } from "next";

// Address of the FastAPI backend. Only the Next.js server reads it: it has no
// NEXT_PUBLIC_ prefix, so it never ends up in the browser's JavaScript.
const backendUrl = process.env.BACKEND_URL;
if (!backendUrl) {
  throw new Error("BACKEND_URL non impostato: copia .env.example in .env.local");
}

// Security headers valid for every response. The Content-Security-Policy is not
// here but in src/proxy.ts, because it changes on every request (it carries the
// nonce).
const isProduction = process.env.NODE_ENV === "production";

const securityHeaders = [
  // The browser must use HTTPS only for two years, subdomains included.
  // Production only: in development the site runs on http://localhost, and some
  // browsers would apply the rule there too, making the site unreachable.
  ...(isProduction
    ? [{ key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains; preload" }]
    : []),
  // The browser must not "guess" a file type other than the declared one.
  { key: "X-Content-Type-Options", value: "nosniff" },
  // Other sites do not get the full address of the page the user comes from.
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  // Turn off the browser features the app does not use. The camera is only for
  // the app itself, to scan the login QR from the phone (ADR-0003): no other
  // site, not even in an iframe.
  { key: "Permissions-Policy", value: "camera=(self), microphone=(), geolocation=(), payment=()" },
];

const nextConfig: NextConfig = {
  // Visitors are not told the site is built with Next.js.
  poweredByHeader: false,

  // On the self-hosted server (ADR-0016) the app runs in the Docker image from
  // apps/web/Dockerfile, which sets NEXT_OUTPUT=standalone: the build puts in
  // .next/standalone only the files "node server.js" needs, without the whole
  // node_modules. In development and CI the normal build stays.
  output: process.env.NEXT_OUTPUT === "standalone" ? "standalone" : undefined,

  // Tailwind 4 with Turbopack goes through this loader for CSS files.
  turbopack: {
    rules: {
      "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" },
    },
  },

  async headers() {
    return [
      { source: "/:path*", headers: securityHeaders },
      {
        // The service worker (ADR-0012): never from the cache, so a new version
        // arrives right away; and its own CSP, because the page does not go
        // through proxy.ts.
        source: "/sw.js",
        headers: [
          { key: "Cache-Control", value: "no-cache, no-store, must-revalidate" },
          { key: "Content-Security-Policy", value: "default-src 'self'; script-src 'self'" },
        ],
      },
    ];
  },

  // The browser calls /api/... on the same domain as the UI and Next.js
  // forwards the request to the backend. This way the session cookie stays on
  // the same domain and the backend does not have to accept calls from other
  // sites (no CORS). See ADR-0001.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backendUrl}/api/:path*` }];
  },
};

export default nextConfig;
