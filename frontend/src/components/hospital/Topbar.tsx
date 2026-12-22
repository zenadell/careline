"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { ThemeSwitch } from "@/components/theme/ThemeSwitch";
import { logout } from "@/lib/api/actions";
import type { CurrentUser, Facility } from "@/lib/types";

export function Topbar({
  user,
  facilities,
  alertCount,
  onOpenMenu,
}: {
  user: CurrentUser;
  facilities: Facility[];
  alertCount: number;
  onOpenMenu: () => void;
}) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [leaving, setLeaving] = useState(false);

  // Sessions belong to one facility, so switching means signing in again for the other one.
  const signOut = async (next = "/login") => {
    setLeaving(true);
    try {
      await logout();
    } catch {
      /* already signed out */
    }
    router.replace(next);
    router.refresh();
  };

  return (
    <header className="sticky top-0 z-20 h-16 bg-surface-card border-b border-outline-variant px-gutter-md sm:px-gutter-lg flex items-center justify-between gap-gutter-md">
      <div className="flex items-center gap-gutter-md flex-1 max-w-md">
        <button
          type="button"
          aria-label="Open navigation"
          onClick={onOpenMenu}
          className="lg:hidden inline-flex items-center justify-center w-9 h-9 rounded border border-outline-variant text-on-surface shrink-0"
        >
          <Icon name="menu" />
        </button>
        <form
          role="search"
          className="relative flex items-center w-full"
          onSubmit={(e) => {
            e.preventDefault();
            router.push(query.trim() ? `/patients?q=${encodeURIComponent(query.trim())}` : "/patients");
          }}
        >
          <Icon name="search" size={18} className="text-text-secondary absolute left-3 pointer-events-none" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label="Search patients"
            placeholder="Search patients by name or hospital number..."
            className="w-full rounded border border-outline bg-surface pl-9 pr-3 py-1.5 text-body-md text-on-surface placeholder:text-text-secondary focus:border-primary focus:ring-2 focus:ring-primary/20 focus:outline-none"
          />
        </form>
      </div>

      <div className="flex items-center gap-gutter-md">
        <div className="hidden md:flex items-center gap-2 px-3 py-1.5 rounded border border-outline-variant bg-surface">
          <Icon name="local_hospital" size={18} className="text-primary" />
          {facilities.length > 1 ? (
            <select
              aria-label="Switch facility (signs you in again)"
              value={user.facilityId}
              disabled={leaving}
              onChange={(e) => signOut(`/login?facility=${e.target.value}&reason=${encodeURIComponent("Sign in again to open the other facility.")}`)}
              className="bg-transparent border-none p-0 pr-6 text-label-md font-label text-on-surface focus:ring-0"
            >
              {facilities.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.name}
                </option>
              ))}
            </select>
          ) : (
            <span className="text-label-md font-label text-on-surface">{facilities[0]?.name}</span>
          )}
        </div>

        <ThemeSwitch className="hidden sm:inline-flex" />

        <Link
          href="/alerts"
          aria-label={alertCount > 0 ? `Notifications: ${alertCount} open alerts` : "Notifications"}
          className="relative inline-flex items-center justify-center w-9 h-9 rounded border border-outline-variant bg-surface-card text-on-surface hover:bg-surface-subtle"
        >
          <Icon name="notifications" />
          {alertCount > 0 && <span className="absolute top-1.5 right-1.5 w-2 h-2 rounded-full bg-critical" />}
        </Link>

        <div className="flex items-center gap-2.5 pl-2 border-l border-outline-variant">
          <div className="w-8 h-8 rounded-full bg-primary text-on-primary flex items-center justify-center font-label text-label-md">{user.initials}</div>
          <div className="hidden sm:block">
            <div className="font-label text-label-md text-on-surface leading-tight">{user.name}</div>
            <div className="text-body-sm text-text-secondary leading-tight">{user.role}</div>
          </div>
          <button
            type="button"
            onClick={() => signOut()}
            disabled={leaving}
            aria-label="Sign out"
            title="Sign out"
            className="inline-flex items-center justify-center w-9 h-9 rounded border border-outline-variant bg-surface-card text-on-surface hover:bg-surface-subtle disabled:opacity-50"
          >
            <Icon name="logout" size={18} />
          </button>
        </div>
      </div>
    </header>
  );
}
