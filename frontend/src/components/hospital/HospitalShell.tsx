"use client";

import { useState } from "react";
import type { CurrentUser, Facility } from "@/lib/types";
import { Sidebar, SidebarContent } from "./Sidebar";
import { Topbar } from "./Topbar";

export function HospitalShell({
  user,
  facilities,
  alertCount,
  children,
}: {
  user: CurrentUser;
  facilities: Facility[];
  alertCount: number;
  children: React.ReactNode;
}) {
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <div className="min-h-screen flex bg-surface">
      <Sidebar alertCount={alertCount} />

      {menuOpen && (
        <div className="lg:hidden fixed inset-0 z-40 flex" role="dialog" aria-modal="true" aria-label="Navigation">
          <div className="w-64 max-w-[85vw] bg-surface-card border-r border-outline-variant flex flex-col justify-between overflow-y-auto">
            <SidebarContent alertCount={alertCount} onNavigate={() => setMenuOpen(false)} />
          </div>
          <button type="button" aria-label="Close navigation" className="flex-1 bg-dark-wine/40" onClick={() => setMenuOpen(false)} />
        </div>
      )}

      <div className="flex-1 flex flex-col min-w-0">
        <Topbar user={user} facilities={facilities} alertCount={alertCount} onOpenMenu={() => setMenuOpen(true)} />
        <main className="flex-1 p-gutter-md sm:p-gutter-lg flex flex-col gap-gutter-lg max-w-[1440px] w-full mx-auto">{children}</main>
      </div>
    </div>
  );
}
