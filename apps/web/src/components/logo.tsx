import Image from "next/image";

import logo from "@/assets/logo.svg";

// The logo is white (eye mark and wordmark): it always goes on a black
// background. Imported instead of taken from public/: Next publishes it under a
// name that changes when the file changes
// (/_next/static/media/logo.<hash>.svg), so browsers and the installed app
// cannot keep the old version. unoptimized: it is an SVG, there is nothing to
// resize or compress.
export default function Logo({ width = 180 }: { width?: number }) {
  return (
    <Image
      src={logo}
      alt="EyesOn"
      width={width}
      height={Math.round((width * logo.height) / logo.width)}
      unoptimized
      priority
    />
  );
}
