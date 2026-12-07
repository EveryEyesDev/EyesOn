import PageHeader from "@/components/page-header";
import StatusBadge from "@/components/status-badge";
import { requestFromPhone } from "@/lib/device";
import { formatDate, formatDateTime } from "@/lib/format";
import { backendGet, requireUser } from "@/lib/session";

import QrScanner from "./qr-scanner";
import UnlinkButton from "./unlink-button";

type Device = {
  id: string;
  device: string;
  ip: string | null;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  long_lived: boolean;
  current: boolean;
};

// Devices (ADR-0003): where you are logged in with your user, like the "linked
// devices" of messaging apps. From here you let a computer in by scanning its
// QR, and close a session you no longer use.
export default async function DevicesPage() {
  await requireUser();
  const devices = (await backendGet<Device[]>("/api/auth/devices")) ?? [];
  const phone = await requestFromPhone();

  return (
    <div className="animate-in space-y-5">
      <PageHeader
        eyebrow="Il tuo accesso"
        title="Dispositivi"
        description="Dove sei entrato con il tuo utente. Dal telefono puoi far entrare un computer inquadrando il QR della pagina di accesso."
      />

      <section className="panel p-5 sm:p-6">
        <p className="section-kicker">Accesso con il QR</p>
        <h2 className="section-title">Collega un computer</h2>
        {/* The phone is always the main device: the camera is only here on the phone. */}
        {phone ? (
          <>
            <p className="mt-1 mb-4 max-w-2xl text-sm text-neutral-500">
              Sul computer metti email e password, poi scegli <strong>Entra con il telefono (QR)</strong>. Qui tocca il
              pulsante e inquadra il QR.
            </p>
            <QrScanner />
          </>
        ) : (
          <p className="mt-1 max-w-2xl text-sm text-neutral-500">
            Il QR si inquadra dal telefono: apri il gestionale sul telefono, vai in <strong>Dispositivi</strong> e tocca{" "}
            <strong>Collega un computer</strong>. Su un computer nuovo, nella pagina di accesso, dopo email e password scegli{" "}
            <strong>Entra con il telefono (QR)</strong>.
          </p>
        )}
      </section>

      <section className="panel p-5 sm:p-6">
        <p className="section-kicker">Sessioni aperte</p>
        <h2 className="section-title">Dispositivi collegati</h2>
        <ul className="mt-4 divide-y divide-neutral-100">
          {devices.map((d) => (
            <li key={d.id} className="flex flex-col gap-3 py-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0">
                <p className="flex flex-wrap items-center gap-2 font-semibold">
                  {d.device}
                  {d.current && <StatusBadge tone="dark">Questo dispositivo</StatusBadge>}
                  {d.long_lived && <StatusBadge tone="outline">Ricordato</StatusBadge>}
                </p>
                <p className="mt-0.5 text-xs text-neutral-500">
                  Ultimo uso {formatDateTime(d.last_seen_at)}
                  {d.ip ? ` · ${d.ip}` : ""} · scade il {formatDate(d.expires_at)}
                </p>
              </div>
              <UnlinkButton id={d.id} device={d.device} current={d.current} />
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
