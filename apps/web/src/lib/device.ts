import { headers } from "next/headers";

// The main device is always the phone: only a computer shows the login QR and
// only a phone scans it. Same rule as the backend
// (services/core/app/auth/devices.py, is_phone), which checks it again: here it
// only avoids showing the wrong button.
const PHONE = /iPhone|iPod|Android.*Mobile|Windows Phone/;

export function isPhone(userAgent: string | null | undefined): boolean {
  return PHONE.test(userAgent ?? "");
}

// From the current request (server components).
export async function requestFromPhone(): Promise<boolean> {
  return isPhone((await headers()).get("user-agent"));
}
