import type { MetadataRoute } from "next";

// Change it every time the icons are redrawn: with a new URL phones and
// browsers download the images again instead of keeping the old ones.
const ICONS = "?v=2";

// The "identity card" of the installable app (PWA, ADR-0002 and ADR-0012):
// name, icons and colors when it is added to the Home screen. Next.js serves it
// as /manifest.webmanifest and links it to every page on its own.
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "EyesOn",
    short_name: "EyesOn",
    description: "Contratti, fatture e spazi temporanei di EyesOn.",
    start_url: "/",
    scope: "/",
    // No address bar: it looks like an installed app.
    display: "standalone",
    background_color: "#000000",
    theme_color: "#000000",
    lang: "it",
    icons: [
      { src: `/icons/icon-192.png${ICONS}`, sizes: "192x192", type: "image/png" },
      { src: `/icons/icon-512.png${ICONS}`, sizes: "512x512", type: "image/png" },
      // Version with padding: Android crops it to a circle without cutting the
      // logo.
      { src: `/icons/icon-maskable-512.png${ICONS}`, sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
