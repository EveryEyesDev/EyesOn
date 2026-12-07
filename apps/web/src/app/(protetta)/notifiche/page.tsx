import PageHeader from "@/components/page-header";
import { backendGet, requireUser } from "@/lib/session";

import DeviceNotifications from "./device-notifications";
import PreferenceSwitch from "./preference-switch";

type Preference = {
  kind: string;
  title: string;
  description: string;
  when: "mattina" | "subito";
  enabled: boolean;
};

const GROUPS: { when: Preference["when"]; title: string; kicker: string }[] = [
  { when: "subito", kicker: "Appena succede", title: "Avvisi immediati" },
  { when: "mattina", kicker: "Ogni mattina alle 8", title: "Riepilogo del giorno" },
];

// Notifications (ADR-0012): enabled once on this device; for each alert type
// you choose whether to receive it. The choices belong to the user, on all
// their devices. The operator role only sees the types that concern it (spots
// and new logins).
export default async function NotificationsPage() {
  await requireUser();
  const preferences = (await backendGet<Preference[]>("/api/notifications/preferences")) ?? [];

  return (
    <div className="animate-in space-y-5">
      <PageHeader
        eyebrow="Il tuo accesso"
        title="Notifiche"
        description="Scegli quali avvisi ricevere sul telefono e sul computer."
      />

      <section className="panel p-5 sm:p-6">
        <p className="section-kicker">Questo dispositivo</p>
        <h2 className="section-title mb-4">Ricevere le notifiche qui</h2>
        <DeviceNotifications />
      </section>

      {GROUPS.map((group) => {
        const items = preferences.filter((p) => p.when === group.when);
        if (items.length === 0) return null;
        return (
          <section key={group.when} className="panel p-5 sm:p-6">
            <p className="section-kicker">{group.kicker}</p>
            <h2 className="section-title">{group.title}</h2>
            <ul className="mt-3 divide-y divide-neutral-100">
              {items.map((p) => (
                <li key={p.kind} className="flex items-center justify-between gap-4 py-4">
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-neutral-950">{p.title}</p>
                    <p className="mt-0.5 text-sm text-neutral-500">{p.description}</p>
                  </div>
                  <PreferenceSwitch kind={p.kind} label={p.title} enabled={p.enabled} />
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}
