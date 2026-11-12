"use client";

import clsx from "clsx";
import {
  BarChart3, Bell, Camera, Cpu, Droplets, FlaskConical, Gauge, LayoutDashboard, LogOut, Menu, Settings, Sprout,
  Tractor, Waves, X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { Spinner } from "./ui";

const NAV = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/farms", label: "Farms", icon: Tractor },
  { href: "/devices", label: "Devices", icon: Cpu },
  { href: "/sensors", label: "Live sensors", icon: Gauge },
  { href: "/irrigation", label: "Irrigation", icon: Droplets },
  { href: "/predictions", label: "Water prediction", icon: Waves },
  { href: "/crop-analysis", label: "Crop analysis", icon: Camera },
  { href: "/analytics", label: "Analytics", icon: BarChart3 },
  { href: "/notifications", label: "Notifications", icon: Bell },
  { href: "/settings", label: "Settings", icon: Settings },
];

function Brand() {
  return (
    <Link href="/dashboard" className="flex items-center gap-2 px-2">
      <span className="rounded-lg bg-brand-600 p-1.5 text-white"><Sprout className="h-5 w-5" /></span>
      <span className="text-sm font-semibold leading-tight text-ink">Smart Irrigation<br /><span className="font-normal text-ink-muted">ML water prediction</span></span>
    </Link>
  );
}

function NavLinks({ unread, onNavigate }: { unread: number; onNavigate?: () => void }) {
  const pathname = usePathname();
  return (
    <nav className="mt-6 flex-1 space-y-0.5" aria-label="Main">
      {NAV.map(({ href, label, icon: Icon }) => {
        const active = pathname === href || pathname.startsWith(`${href}/`);
        return (
          <Link key={href} href={href} onClick={onNavigate} aria-current={active ? "page" : undefined}
            className={clsx("flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              active ? "bg-brand-50 text-brand-800" : "text-ink-secondary hover:bg-surface-muted hover:text-ink")}>
            <Icon className={clsx("h-4.5 w-4.5 h-[18px] w-[18px]", active ? "text-brand-700" : "text-ink-muted")} />
            <span className="flex-1">{label}</span>
            {href === "/notifications" && unread > 0 && (
              <span className="tabular rounded-full bg-status-critical px-1.5 py-0.5 text-[10px] font-semibold leading-none text-white">{unread > 99 ? "99+" : unread}</span>
            )}
          </Link>
        );
      })}
    </nav>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const { user, loading, logout, system } = useAuth();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const unread = useApi<{ unread: number }>(user ? "/notifications/unread-count" : null, 15000);

  useEffect(() => {
    if (!loading && !user) router.replace("/login");
  }, [loading, user, router]);

  if (loading || !user) return <div className="flex min-h-screen items-center justify-center"><Spinner /></div>;

  const count = unread.data?.unread ?? 0;
  const signOut = async () => { await logout(); router.replace("/login"); };
  const account = (
    <div className="border-t border-line pt-3">
      <p className="truncate px-3 text-sm font-medium text-ink">{user.full_name || user.email}</p>
      <p className="truncate px-3 text-xs text-ink-muted">{user.email}</p>
      <button onClick={signOut} className="mt-2 flex w-full items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium text-ink-secondary hover:bg-surface-muted">
        <LogOut className="h-[18px] w-[18px] text-ink-muted" /> Sign out
      </button>
    </div>
  );

  return (
    <div className="min-h-screen lg:flex">
      {/* desktop sidebar */}
      <aside className="hidden w-64 shrink-0 flex-col border-r border-line bg-white px-3 py-5 lg:sticky lg:top-0 lg:flex lg:h-screen">
        <Brand />
        <NavLinks unread={count} />
        {account}
      </aside>

      {/* mobile top bar + drawer */}
      <header className="sticky top-0 z-30 flex items-center justify-between border-b border-line bg-white px-4 py-3 lg:hidden">
        <Brand />
        <button onClick={() => setOpen(true)} className="relative rounded-md p-2 text-ink-secondary hover:bg-surface-muted" aria-label="Open menu">
          <Menu className="h-5 w-5" />
          {count > 0 && <span className="absolute right-1 top-1 h-2 w-2 rounded-full bg-status-critical" />}
        </button>
      </header>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Menu">
          <div className="absolute inset-0 bg-black/40" onClick={() => setOpen(false)} />
          <div className="absolute inset-y-0 left-0 flex w-72 max-w-[85vw] flex-col bg-white px-3 py-5 shadow-xl">
            <div className="flex items-center justify-between">
              <Brand />
              <button onClick={() => setOpen(false)} className="rounded-md p-2 text-ink-muted hover:bg-surface-muted" aria-label="Close menu"><X className="h-5 w-5" /></button>
            </div>
            <NavLinks unread={count} onNavigate={() => setOpen(false)} />
            {account}
          </div>
        </div>
      )}

      <div className="min-w-0 flex-1">
        {system?.simulator_enabled && (
          <div className="flex items-center gap-2 border-b border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-900 sm:px-8">
            <FlaskConical className="h-3.5 w-3.5 shrink-0" />
            <span><strong>Mock mode is enabled.</strong> Simulated devices can be created; everything they produce is labelled “Simulated” and is not real field data.</span>
          </div>
        )}
        <main className="mx-auto w-full max-w-7xl px-4 py-6 sm:px-8 sm:py-8">{children}</main>
      </div>
    </div>
  );
}
