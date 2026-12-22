"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Icon } from "@/components/ui/Icon";
import { LogoMark } from "@/components/ui/Logo";
import { primaryNav, secondaryNav, type NavItem } from "./nav";

function NavLink({ item, alertCount, onNavigate }: { item: NavItem; alertCount: number; onNavigate?: () => void }) {
  const pathname = usePathname();
  const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
  return (
    <Link
      href={item.href}
      onClick={onNavigate}
      aria-current={active ? "page" : undefined}
      className={`flex items-center justify-between px-3 py-2.5 rounded transition-colors duration-state-change ${
        active ? "bg-primary text-on-primary" : "text-on-surface hover:bg-soft-blush hover:text-primary"
      }`}
    >
      <span className="flex items-center gap-3">
        <Icon name={item.icon} />
        <span className="font-label text-label-lg">{item.label}</span>
      </span>
      {item.badge === "alerts" && alertCount > 0 && (
        <span className="inline-flex items-center justify-center min-w-[20px] h-5 px-1.5 rounded-full bg-critical text-on-critical tabular-nums">
          <span className="font-label text-label-sm">
            <span className="sr-only">Open alerts: </span>
            {alertCount}
          </span>
        </span>
      )}
    </Link>
  );
}

export function SidebarContent({ alertCount, onNavigate }: { alertCount: number; onNavigate?: () => void }) {
  return (
    <>
      <div className="p-gutter-md flex flex-col gap-gutter-lg">
        <Link href="/overview" onClick={onNavigate} className="flex items-center gap-gutter-sm px-2 py-1">
          <div className="w-9 h-9 rounded bg-primary text-on-primary flex items-center justify-center shrink-0">
            <LogoMark />
          </div>
          <div>
            <div className="font-headline text-headline-sm text-primary leading-tight">CareLine</div>
            <div className="font-label text-label-sm text-text-secondary">Maternal Follow-up</div>
          </div>
        </Link>
        <nav aria-label="Main navigation" className="flex flex-col gap-1">
          {primaryNav.map((item) => (
            <NavLink key={item.href} item={item} alertCount={alertCount} onNavigate={onNavigate} />
          ))}
          <div className="my-2 border-t border-outline-variant" />
          {secondaryNav.map((item) => (
            <NavLink key={item.href} item={item} alertCount={alertCount} onNavigate={onNavigate} />
          ))}
        </nav>
      </div>
      <div className="p-gutter-md border-t border-outline-variant">
        <div className="rounded bg-soft-blush p-3 flex flex-col gap-1">
          <span className="font-label text-label-md text-on-soft-blush">Voice-First Monitoring</span>
          <span className="text-body-sm text-on-soft-blush">Automated PSTN calls active in English, Yoruba, Hausa &amp; Igbo.</span>
        </div>
      </div>
    </>
  );
}

export function Sidebar({ alertCount }: { alertCount: number }) {
  return (
    <aside className="hidden lg:flex lg:flex-col lg:w-64 lg:shrink-0 bg-surface-card border-r border-outline-variant justify-between sticky top-0 h-screen overflow-y-auto">
      <SidebarContent alertCount={alertCount} />
    </aside>
  );
}
