"use client";

// The shell of every page behind login, as in the design prototype (ADR-0023):
// a fixed black menu on the left (on desktop), a top bar with the page path,
// content in the middle. On the phone the menu opens from the top-left button
// and closes when you tap an item or the dark backdrop. It is a client
// component only to open and close the menu and to know which page you are on
// (usePathname).

import Link from "next/link";
import { usePathname } from "next/navigation";
import { type ReactNode, useState } from "react";

import Icon from "@/components/icons";
import Logo from "@/components/logo";
import MobileRows from "@/components/mobile-rows";
import type { Menu, Section } from "@/lib/navigation";

import LogoutButton from "./logout-button";

type Props = { menu: Menu; userName: string; roleLabel: string; children: ReactNode };

// "Mario Rossi" -> "MR": the circle with the user's initials.
function initials(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  return (words.length > 1 ? words[0][0] + words[words.length - 1][0] : (words[0] ?? "?").slice(0, 2)).toUpperCase();
}

export default function Shell({ menu, userName, roleLabel, children }: Props) {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);

  const isActive = (href: string) => (href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`));
  const all: { group: string; section: Section }[] = [
    ...menu.main.map((section) => ({ group: "Gestionale", section })),
    ...menu.groups.flatMap((group) => group.items.map((section) => ({ group: group.label, section }))),
  ];
  // The pages of your own account are not in the sections menu: they take the
  // title at the top from here.
  const ACCOUNT_PAGES: Record<string, string> = {
    "/dispositivi": "Dispositivi",
    "/notifiche": "Notifiche",
    "/cambia-password": "Cambia password",
  };
  const accountPage = ACCOUNT_PAGES[pathname];
  const current =
    all.find((item) => isActive(item.section.href)) ??
    (accountPage ? { group: "Il tuo accesso", section: { href: pathname, label: accountPage } as Section } : undefined);

  const item = (section: Section) => (
    <Link
      key={section.href}
      href={section.href}
      onClick={() => setOpen(false)}
      aria-current={isActive(section.href) ? "page" : undefined}
      className={`nav-item ${isActive(section.href) ? "nav-active" : ""}`}
    >
      <Icon name={section.icon} />
      <span>{section.label}</span>
    </Link>
  );

  return (
    <div className="min-h-screen bg-[#f5f5f3] text-neutral-950">
      {open && <button type="button" aria-label="Chiudi menu" className="fixed inset-0 z-40 bg-black/30 lg:hidden" onClick={() => setOpen(false)} />}
      <aside className={`sidebar ${open ? "translate-x-0" : "-translate-x-full"} lg:translate-x-0`}>
        <div className="flex h-18 items-center justify-between px-5">
          <Link href="/" aria-label="Vai alla dashboard" onClick={() => setOpen(false)}>
            <Logo width={150} />
          </Link>
          <button type="button" aria-label="Chiudi menu" className="icon-button lg:hidden" onClick={() => setOpen(false)}>
            <Icon name="chiudi" />
          </button>
        </div>
        <div className="mx-4 border-t border-neutral-800" />
        <nav aria-label="Sezioni" className="flex-1 overflow-y-auto px-3 py-5">
          <p className="nav-heading">Sezioni</p>
          <div className="space-y-1">{menu.main.map(item)}</div>
          {menu.groups.map((group) => (
            <div key={group.label}>
              <p className="nav-heading mt-7">{group.label}</p>
              <div className="space-y-1">{group.items.map(item)}</div>
            </div>
          ))}
        </nav>
        <div className="m-3 rounded-xl border border-neutral-800 p-3">
          <div className="mb-3 flex items-center gap-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-full bg-white text-[11px] font-bold text-black">{initials(userName)}</div>
            <div className="min-w-0 flex-1">
              <p className="truncate text-xs font-medium">{userName}</p>
              <p className="truncate text-[10px] text-neutral-500">{roleLabel}</p>
            </div>
          </div>
          <Link
            href="/cambia-password"
            onClick={() => setOpen(false)}
            className={`nav-item h-8! px-2! text-xs ${isActive("/cambia-password") ? "nav-active" : ""}`}
          >
            <Icon name="chiave" size={15} />
            <span>Cambia password</span>
          </Link>
          <Link
            href="/dispositivi"
            onClick={() => setOpen(false)}
            className={`nav-item h-8! px-2! text-xs ${isActive("/dispositivi") ? "nav-active" : ""}`}
          >
            <Icon name="dispositivi" size={15} />
            <span>Dispositivi</span>
          </Link>
          <Link
            href="/notifiche"
            onClick={() => setOpen(false)}
            className={`nav-item h-8! px-2! text-xs ${isActive("/notifiche") ? "nav-active" : ""}`}
          >
            <Icon name="campanella" size={15} />
            <span>Notifiche</span>
          </Link>
          <LogoutButton />
        </div>
      </aside>

      <div className="lg:pl-[228px]">
        <header className="topbar">
          <button type="button" className="icon-button lg:hidden" onClick={() => setOpen(true)} aria-label="Apri menu" aria-expanded={open}>
            <Icon name="menu" />
          </button>
          <div className="hidden items-center gap-2 text-xs text-neutral-500 sm:flex">
            <span>{current?.group ?? "Gestionale"}</span>
            <Icon name="destra" size={13} />
            <span className="font-medium text-neutral-900">{current?.section.label ?? "EyesOn"}</span>
          </div>
          <div className="ml-auto flex items-center gap-2">
            <span className="text-xs text-neutral-500 sm:hidden">{current?.section.label}</span>
            <div className="ml-1 h-8 w-px bg-neutral-200" />
            <div className="flex h-7 w-7 items-center justify-center rounded-full bg-neutral-900 text-[9px] font-bold text-white" title={userName}>
              {initials(userName)}
            </div>
          </div>
        </header>
        <main className="mx-auto max-w-[1600px] px-4 py-6 sm:px-7 sm:py-8 xl:px-10">{children}</main>
        <MobileRows />
      </div>
    </div>
  );
}
