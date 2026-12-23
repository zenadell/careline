"use client";

import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { spring } from "@/components/motion/Motion";
import { ThemeSwitch } from "@/components/theme/ThemeSwitch";
import { Icon } from "@/components/ui/Icon";
import { LogoMark } from "@/components/ui/Logo";
import { button } from "@/components/ui/button";
import { logout } from "@/lib/api/actions";
import { adminNav, hospitalNav, isActive, type NavSection } from "./nav";

export interface ShellUser {
  name: string;
  initials: string;
  role: string;
}

interface ShellProps {
  portal: "hospital" | "admin";
  user: ShellUser;
  greeting: string;
  today: string;
  counts: { alerts?: number; pending?: number };
  facilities?: { id: string; name: string }[];
  facilityId?: string;
  children: React.ReactNode;
}

const PORTAL = {
  hospital: { nav: hospitalNav, home: "/overview", login: "/login", tagline: "Maternal Follow-up", bell: "/alerts" },
  admin: { nav: adminNav, home: "/admin", login: "/admin/login", tagline: "Platform Admin", bell: "/admin/facilities?status=pending" },
} as const;

/** Floating-card dashboard layout shared by the hospital and admin portals. */
export function AppShell(props: ShellProps) {
  const { portal, user, greeting, today, counts, children } = props;
  const cfg = PORTAL[portal];
  const [drawer, setDrawer] = useState(false);
  const bellCount = portal === "hospital" ? (counts.alerts ?? 0) : (counts.pending ?? 0);


  return (
    <div className="min-h-screen bg-canvas lg:p-4 flex gap-4">
      <aside className="hidden lg:flex w-[248px] shrink-0 sticky top-4 h-[calc(100vh-2rem)]">
        <SidebarBody {...props} cfg={cfg} layoutId="nav-pill" />
      </aside>

      <AnimatePresence>
        {drawer && (
          <motion.div className="lg:hidden fixed inset-0 z-50 flex" role="dialog" aria-modal="true" aria-label="Navigation" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
            <motion.div
              className="w-[272px] max-w-[86vw] h-dvh p-3 pt-[max(0.75rem,env(safe-area-inset-top))] pb-[max(0.75rem,env(safe-area-inset-bottom))]"
              initial={{ x: -300 }}
              animate={{ x: 0 }}
              exit={{ x: -300 }}
              transition={spring}
              // Close the drawer when a link inside it is tapped.
              onClickCapture={(e) => (e.target as HTMLElement).closest("a") && setDrawer(false)}
            >
              <SidebarBody {...props} cfg={cfg} layoutId="nav-pill-drawer" />
            </motion.div>
            <button type="button" aria-label="Close navigation" className="flex-1 bg-dark-wine/30 backdrop-blur-[2px]" onClick={() => setDrawer(false)} />
          </motion.div>
        )}
      </AnimatePresence>

      <div className="flex-1 min-w-0 flex flex-col">
        <header className="sticky top-0 lg:top-4 z-30 pt-[max(0.75rem,env(safe-area-inset-top))] bg-canvas/85 backdrop-blur-md lg:bg-transparent lg:backdrop-blur-none px-4 lg:px-2 py-3 lg:pt-1 lg:pb-4 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <button type="button" aria-label="Open navigation" onClick={() => setDrawer(true)} className={`${button.round} lg:hidden`}>
              <Icon name="menu" />
            </button>
            <motion.div initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} transition={spring} className="min-w-0">
              <p className="font-headline text-[18px] leading-6 sm:text-[24px] sm:leading-8 text-on-surface truncate">
                {greeting}, {user.name.split(" ")[0]}
              </p>
              <p className="text-body-sm text-text-secondary truncate hidden sm:block">{today}</p>
            </motion.div>
          </div>
          <div className="flex items-center gap-1.5 sm:gap-2.5 shrink-0">
            {portal === "hospital" && <SearchButton />}
            <Link href={cfg.bell} aria-label={bellCount ? `${bellCount} need attention` : "Notifications"} className={`${button.round} relative`}>
              <Icon name="notifications" size={20} />
              {bellCount > 0 && (
                <span className="absolute top-2 right-2.5 flex h-2.5 w-2.5">
                  <span className="absolute inset-0 rounded-full bg-critical animate-ping opacity-60" />
                  <span className="relative h-2.5 w-2.5 rounded-full bg-critical ring-2 ring-surface-card" />
                </span>
              )}
            </Link>
            {/* Wrapped: the switch sets its own display, which would override "hidden". On phones it lives in the profile menu. */}
            <div className="hidden md:block">
              <ThemeSwitch />
            </div>
            <ProfileMenu user={user} login={cfg.login} />
          </div>
        </header>
        <main className="flex-1 px-4 pb-8 lg:px-2 flex flex-col gap-5 max-w-[1400px] w-full">{children}</main>
      </div>
    </div>
  );
}

function SidebarBody({
  portal,
  counts,
  facilities,
  facilityId,
  cfg,
  layoutId,
}: ShellProps & { cfg: (typeof PORTAL)[keyof typeof PORTAL]; layoutId: string }) {
  const pathname = usePathname();
  return (
    <div className="w-full h-full cl-card !rounded-[28px] flex flex-col overflow-y-auto overscroll-contain [scrollbar-width:thin] [scrollbar-color:var(--color-outline-variant)_transparent] [&>*]:shrink-0">
      <Link href={cfg.home} className="flex items-center gap-2.5 px-5 pt-6 pb-4 [@media(max-height:700px)]:pt-4 [@media(max-height:700px)]:pb-2">
        <motion.span whileHover={{ rotate: -8, scale: 1.06 }} className="w-9 h-9 rounded-xl bg-primary text-on-primary flex items-center justify-center shadow-[0_8px_18px_-8px_var(--color-glow)]">
          <LogoMark size={22} />
        </motion.span>
        <span>
          <span className="block font-headline text-headline-sm text-on-surface leading-tight">CareLine</span>
          <span className="block text-[11px] font-label text-text-secondary">{cfg.tagline}</span>
        </span>
      </Link>

      {portal === "hospital" && facilities && facilities.length > 0 && <FacilityPill facilities={facilities} facilityId={facilityId} />}

      <nav aria-label="Main navigation" className="px-3 flex flex-col gap-4 pt-2 [@media(max-height:700px)]:gap-2">
        {cfg.nav.map((section: NavSection) => (
          <div key={section.title} className="flex flex-col gap-0.5">
            <span className="px-3 pb-1 text-[11px] font-label uppercase tracking-[0.08em] text-text-secondary/80">{section.title}</span>
            {section.items.map((item) => {
              const active = isActive(pathname, item.href);
              const n = item.badge ? (counts[item.badge === "alerts" ? "alerts" : "pending"] ?? 0) : 0;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className={`group relative flex items-center gap-3 px-3 py-2.5 [@media(max-height:700px)]:py-2 rounded-2xl font-label text-label-lg transition-colors duration-state-change ${
                    active ? "text-on-primary" : "text-on-surface/80 hover:text-primary hover:bg-soft-blush/60"
                  }`}
                >
                  {active && (
                    <motion.span layoutId={layoutId} transition={spring} className="absolute inset-0 rounded-2xl bg-primary shadow-[0_12px_24px_-12px_var(--color-glow)]" />
                  )}
                  <span className="relative flex items-center gap-3 flex-1">
                    <Icon name={item.icon} size={20} className="transition-transform duration-surface-enter group-hover:scale-110" />
                    {item.label}
                  </span>
                  {n > 0 && (
                    <span className={`relative min-w-5 h-5 px-1.5 rounded-full text-[11px] font-label tabular-nums flex items-center justify-center ${active ? "bg-on-primary text-primary" : "bg-critical text-on-critical"}`}>
                      <span className="sr-only">{item.badge === "alerts" ? "Open alerts: " : "Pending: "}</span>
                      {n}
                    </span>
                  )}
                </Link>
              );
            })}
          </div>
        ))}
      </nav>

      <div className="flex-1 min-h-3" aria-hidden="true" />
      <PromoCard portal={portal} />
      <SidebarSignOut login={cfg.login} />
    </div>
  );
}

/** Always-visible sign out at the foot of the sidebar (and the phone drawer). */
function SidebarSignOut({ login }: { login: string }) {
  const router = useRouter();
  const [leaving, setLeaving] = useState(false);
  return (
    <button
      type="button"
      disabled={leaving}
      onClick={async () => {
        setLeaving(true);
        try {
          await logout();
        } catch {
          /* already signed out */
        }
        router.replace(login);
        router.refresh();
      }}
      className="group mx-3 mb-3 flex items-center gap-3 rounded-2xl px-3 py-2.5 font-label text-label-lg text-on-surface/80 transition-colors hover:bg-critical-container/70 hover:text-critical disabled:opacity-60"
    >
      <Icon name={leaving ? "progress_activity" : "logout"} size={20} className={leaving ? "animate-spin" : "transition-transform group-hover:translate-x-0.5"} />
      {leaving ? "Signing out…" : "Sign out"}
    </button>
  );
}

function PromoCard({ portal }: { portal: "hospital" | "admin" }) {
  const c =
    portal === "hospital"
      ? { icon: "support_agent", title: "CareLine Voice is live", body: "Check-in calls in Pidgin, English, Yoruba, Hausa & Igbo.", href: "/calls", cta: "Open call log" }
      : { icon: "verified_user", title: "Tamper-proof audit", body: "Every action is chained and can be verified at any time.", href: "/admin/audit", cta: "Verify audit trail" };
  return (
    <div className="m-3 relative overflow-hidden rounded-3xl p-4 text-white [@media(max-height:640px)]:hidden bg-[linear-gradient(150deg,#2b0a15_0%,#4a0b20_60%,#6d102b_100%)]">
      <span aria-hidden="true" className="absolute -right-6 -top-8 w-28 h-28 rounded-full border-[14px] border-white/5" />
      <span aria-hidden="true" className="absolute -right-2 bottom-6 w-16 h-16 rounded-full border-[10px] border-white/5" />
      <span className="relative w-9 h-9 rounded-xl bg-white/12 flex items-center justify-center mb-3 [@media(max-height:780px)]:hidden">
        <Icon name={c.icon} size={20} />
        <span className="absolute -top-0.5 -right-0.5 h-2.5 w-2.5 rounded-full bg-[#4ade80] ring-2 ring-[#2b0a15]" />
      </span>
      <p className="relative font-headline text-headline-sm">{c.title}</p>
      <p className="relative text-body-sm text-white/70 mt-1 [@media(max-height:780px)]:hidden">{c.body}</p>
      <Link href={c.href} className="relative mt-3 flex items-center justify-center gap-1.5 rounded-full bg-white text-[#4a0b20] py-2 font-label text-label-md transition-transform hover:-translate-y-0.5">
        {c.cta}
        <Icon name="arrow_forward" size={16} />
      </Link>
    </div>
  );
}

function FacilityPill({ facilities, facilityId }: { facilities: { id: string; name: string }[]; facilityId?: string }) {
  const router = useRouter();
  const current = facilities.find((f) => f.id === facilityId) ?? facilities[0];
  const switchTo = async (id: string) => {
    try {
      await logout();
    } catch {
      /* already signed out */
    }
    // A session belongs to one facility, so switching means signing in again.
    router.replace(`/login?facility=${id}&reason=${encodeURIComponent("Sign in again to open the other facility.")}`);
  };
  return (
    <div className="mx-4 mb-2 flex items-center gap-2 rounded-2xl bg-soft-blush/70 px-3 py-2">
      <Icon name="local_hospital" size={18} className="text-primary shrink-0" />
      {facilities.length > 1 ? (
        <select aria-label="Switch facility (signs you in again)" value={current.id} onChange={(e) => switchTo(e.target.value)} className="min-w-0 flex-1 bg-transparent border-none p-0 pr-6 text-label-md font-label text-on-soft-blush focus:ring-0">
          {facilities.map((f) => (
            <option key={f.id} value={f.id}>
              {f.name}
            </option>
          ))}
        </select>
      ) : (
        <span className="min-w-0 truncate text-label-md font-label text-on-soft-blush" title={current.name}>
          {current.name}
        </span>
      )}
    </div>
  );
}

function SearchButton() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  return (
    <form
      role="search"
      onSubmit={(e) => {
        e.preventDefault();
        router.push(q.trim() ? `/patients?q=${encodeURIComponent(q.trim())}` : "/patients");
        setOpen(false);
      }}
      className="relative flex items-center"
    >
      <AnimatePresence initial={false}>
        {open && (
          <motion.input
            key="q"
            autoFocus
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onBlur={() => !q && setOpen(false)}
            aria-label="Search patients"
            placeholder="Search patients…"
            initial={{ width: 0, opacity: 0 }}
            animate={{ width: 220, opacity: 1 }}
            exit={{ width: 0, opacity: 0 }}
            transition={spring}
            className="absolute right-0 max-w-[calc(100vw-2rem)] h-10 rounded-full border border-outline-variant bg-surface-card pl-4 pr-11 text-body-md text-on-surface placeholder:text-text-secondary focus:border-primary focus:ring-2 focus:ring-primary/20 focus:outline-none"
          />
        )}
      </AnimatePresence>
      <button type={open ? "submit" : "button"} onClick={() => !open && setOpen(true)} aria-label="Search patients" className={`${button.round} relative z-10`}>
        <Icon name="search" size={20} />
      </button>
    </form>
  );
}

function ProfileMenu({ user, login }: { user: ShellUser; login: string }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const signOut = async () => {
    setLeaving(true);
    try {
      await logout();
    } catch {
      /* already signed out */
    }
    router.replace(login);
    router.refresh();
  };
  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-haspopup="menu"
        className="flex items-center gap-2.5 rounded-full pl-1 pr-1 md:pr-3 py-1 bg-surface-card border border-outline-variant/70 hover:bg-soft-blush/60 transition-colors"
      >
        <span className="w-8 h-8 rounded-full bg-[linear-gradient(135deg,#8f1d3d,#b83259)] text-white flex items-center justify-center font-label text-label-md">{user.initials}</span>
        <span className="hidden md:block text-left">
          <span className="block font-label text-label-md text-on-surface leading-tight max-w-36 truncate">{user.name}</span>
          <span className="block text-[11px] text-text-secondary leading-tight">{user.role}</span>
        </span>
        <Icon name="expand_more" size={18} className={`hidden md:block text-text-secondary transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      <AnimatePresence>
        {open && (
          <>
            <button type="button" aria-hidden="true" tabIndex={-1} className="fixed inset-0 z-40 cursor-default" onClick={() => setOpen(false)} />
            <motion.div
              role="menu"
              initial={{ opacity: 0, y: -6, scale: 0.97 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: -6, scale: 0.97 }}
              transition={spring}
              className="absolute right-0 top-12 z-50 w-64 cl-card !rounded-2xl p-2 origin-top-right"
            >
              <div className="px-3 py-2 md:hidden">
                <p className="font-label text-label-md text-on-surface">{user.name}</p>
                <p className="text-body-sm text-text-secondary">{user.role}</p>
              </div>
              <div className="px-3 py-2 flex items-center justify-between gap-2 md:hidden">
                <span className="text-body-sm text-text-secondary">Theme</span>
                <ThemeSwitch />
              </div>
              <button type="button" role="menuitem" onClick={signOut} disabled={leaving} className="w-full flex items-center gap-2 px-3 py-2 rounded-xl text-left font-label text-label-lg text-critical hover:bg-critical-container disabled:opacity-50">
                <Icon name="logout" size={18} />
                {leaving ? "Signing out…" : "Sign out"}
              </button>
            </motion.div>
          </>
        )}
      </AnimatePresence>
    </div>
  );
}
