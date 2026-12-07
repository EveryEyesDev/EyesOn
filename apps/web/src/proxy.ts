import { NextResponse, type NextRequest } from "next/server";

// The Content-Security-Policy tells the browser where it can load scripts,
// styles and images from. If someone managed to inject a <script> into a page
// (XSS), the browser would not run it because it lacks the right nonce. The
// nonce is a random value generated on every request: it cannot be guessed.
// See ADR-0005.

// Same name the backend uses (services/core/app/auth/sessions.py).
const SESSION_COOKIE = "__Host-sessione";
const PUBLIC_PATHS = ["/login"];

export function proxy(request: NextRequest) {
  // Without a session cookie there is no point rendering the page: go to the
  // login. It is only a quick check that the cookie is present: if the cookie
  // is there but expired or forged, the backend finds out and the page
  // redirects to the login.
  if (
    !request.cookies.has(SESSION_COOKIE) &&
    !PUBLIC_PATHS.includes(request.nextUrl.pathname)
  ) {
    return NextResponse.redirect(new URL("/login", request.url));
  }

  const nonce = Buffer.from(crypto.randomUUID()).toString("base64");
  const isDev = process.env.NODE_ENV === "development";

  // In development React uses eval and inline styles for its error messages:
  // they are allowed only there, never in production.
  const csp = [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${isDev ? " 'unsafe-eval'" : ""}`,
    `style-src 'self' ${isDev ? "'unsafe-inline'" : `'nonce-${nonce}'`}`,
    "img-src 'self' blob: data:",
    "font-src 'self'",
    // The notifications service worker and the installable app manifest.
    "worker-src 'self'",
    "manifest-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    // No site can show the app inside an iframe (clickjacking).
    "frame-ancestors 'none'",
    // Turns every http request into https. Production only: in development some
    // browsers apply it to http://localhost too, which has no https, and the
    // page no longer opens (ERR_SSL_PROTOCOL_ERROR).
    ...(isDev ? [] : ["upgrade-insecure-requests"]),
  ].join("; ");

  // Next.js reads the CSP from the request to put the nonce on its scripts.
  const requestHeaders = new Headers(request.headers);
  requestHeaders.set("Content-Security-Policy", csp);

  const response = NextResponse.next({ request: { headers: requestHeaders } });
  response.headers.set("Content-Security-Policy", csp);
  return response;
}

export const config = {
  matcher: [
    {
      // /api calls go to the backend and return JSON, static files run no code:
      // they do not need the CSP. Public files with an extension (logo, icons,
      // manifest, service worker) are excluded too: they must show on the login
      // page as well, before there is a session.
      source: "/((?!api|_next/static|_next/image|.*\\.(?:svg|png|ico|webmanifest|js)$).*)",
      missing: [
        { type: "header", key: "next-router-prefetch" },
        { type: "header", key: "purpose", value: "prefetch" },
      ],
    },
  ],
};
