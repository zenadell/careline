"use client";

import { AnimatePresence, motion } from "motion/react";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { Segmented } from "@/components/dashboard/widgets";
import { Icon } from "@/components/ui/Icon";
import { Pill } from "@/components/ui/Pill";
import { button, field } from "@/components/ui/button";
import { Dialog } from "@/components/ui/Dialog";
import { useToast } from "@/components/ui/useToast";
import { resetUserPassword, userAction, type UserAction } from "@/lib/api/actions";
import type { AdminUser } from "@/lib/api/admin";
import { errorMessage } from "@/lib/api/errors";
import { fmtDateTime, initials, roleLabel } from "@/lib/api/map";

type Filter = "all" | "staff" | "admins" | "attention";

export function UsersView({ users, selfId }: { users: AdminUser[]; selfId: string }) {
  const router = useRouter();
  const { toast, node } = useToast();
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [busy, setBusy] = useState<string | null>(null);
  const [fresh, setFresh] = useState<{ name: string; password: string } | null>(null);

  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return users.filter((u) => {
      if (filter === "staff" && u.kind === "platform_admin") return false;
      if (filter === "admins" && u.kind !== "platform_admin") return false;
      if (filter === "attention" && u.is_active && !u.locked) return false;
      if (!needle) return true;
      return [u.full_name, u.email, ...u.memberships.map((m) => m.hospital)].some((s) => s.toLowerCase().includes(needle));
    });
  }, [users, q, filter]);

  const run = async (u: AdminUser, action: UserAction) => {
    if (action === "disable" && !window.confirm(`Turn off access for ${u.full_name}? They will be signed out everywhere.`)) return;
    setBusy(u.id + action);
    try {
      await userAction(u.id, action);
      toast(`${u.full_name}: ${action === "disable" ? "access turned off" : action === "enable" ? "access turned on" : "unlocked"}`);
      router.refresh();
    } catch (e) {
      toast(errorMessage(e), "error");
    } finally {
      setBusy(null);
    }
  };

  const reset = async (u: AdminUser) => {
    if (!window.confirm(`Give ${u.full_name} a new password? The old one stops working and they are signed out everywhere.`)) return;
    setBusy(u.id + "reset");
    try {
      setFresh({ name: u.full_name, password: (await resetUserPassword(u.id)).temporary_password });
      router.refresh();
    } catch (e) {
      toast(errorMessage(e), "error");
    } finally {
      setBusy(null);
    }
  };

  const attention = users.filter((u) => !u.is_active || u.locked).length;

  return (
    <section className="cl-card overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 p-5 border-b border-outline-variant/70">
        <Segmented<Filter>
          label="Show"
          value={filter}
          onChange={setFilter}
          options={[
            { value: "all", label: `All (${users.length})` },
            { value: "staff", label: "Facility staff" },
            { value: "admins", label: "Platform admins" },
            { value: "attention", label: `Needs attention (${attention})` },
          ]}
        />
        <label className="relative w-full sm:w-72">
          <span className="sr-only">Search accounts</span>
          <Icon name="search" size={18} className="absolute left-3 top-1/2 -translate-y-1/2 text-text-secondary" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name, email or facility" className={`${field} pl-9 rounded-full`} />
        </label>
      </div>

      <ul className="divide-y divide-outline-variant/70">
        <AnimatePresence initial={false}>
          {shown.map((u, i) => {
            const self = u.id === selfId;
            return (
              <motion.li
                key={u.id}
                layout
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0, transition: { delay: Math.min(i, 12) * 0.025 } }}
                exit={{ opacity: 0 }}
                className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3.5 hover:bg-canvas-raised transition-colors"
              >
                <span className={`w-10 h-10 rounded-full flex items-center justify-center font-label text-label-md shrink-0 ${u.is_active ? "bg-soft-blush text-primary" : "bg-surface-subtle text-text-secondary"}`}>
                  {initials(u.full_name)}
                </span>
                <span className="flex-1 min-w-[12rem]">
                  <span className="flex items-center gap-2">
                    <span className="font-label text-label-lg text-on-surface">{u.full_name}</span>
                    {self && <span className="rounded-full bg-surface-subtle px-2 text-[11px] text-text-secondary">You</span>}
                  </span>
                  <span className="block text-body-sm text-text-secondary truncate">{u.email}</span>
                </span>
                <span className="min-w-[11rem] text-body-sm text-on-surface">
                  {u.kind === "platform_admin" ? (
                    <span className="inline-flex items-center gap-1 text-primary font-label">
                      <Icon name="shield_person" size={16} /> Platform admin
                    </span>
                  ) : u.memberships.length ? (
                    u.memberships.map((m) => (
                      <span key={m.hospital} className={`block ${m.active ? "" : "line-through text-text-secondary"}`}>
                        {m.hospital} <span className="text-text-secondary">· {roleLabel(m.role)}</span>
                      </span>
                    ))
                  ) : (
                    <span className="text-text-secondary">No facility</span>
                  )}
                </span>
                <span className="flex flex-wrap gap-1.5 min-w-[9rem]">
                  <Pill tone={u.is_active ? "success" : "neutral"}>{u.is_active ? "Active" : "Off"}</Pill>
                  {u.locked && <Pill tone="warning">Locked</Pill>}
                  <Pill tone={u.mfa_enabled ? "info" : "neutral"} dot={false}>
                    {u.mfa_enabled ? "2-step on" : "2-step off"}
                  </Pill>
                </span>
                <span className="w-36 text-body-sm text-text-secondary hidden lg:block">{u.last_login_at ? fmtDateTime(u.last_login_at) : "Never signed in"}</span>
                <span className="flex items-center gap-1.5 ml-auto">
                  {u.locked && (
                    <button type="button" disabled={busy !== null} onClick={() => run(u, "unlock")} className={button.small}>
                      <Icon name="lock_open" size={16} /> Unlock
                    </button>
                  )}
                  {!self && u.is_active && (
                    <button type="button" disabled={busy !== null} onClick={() => reset(u)} className={button.small}>
                      <Icon name="password" size={16} /> Reset password
                    </button>
                  )}
                  {!self &&
                    (u.is_active ? (
                      <button type="button" disabled={busy !== null} onClick={() => run(u, "disable")} className={button.small}>
                        <Icon name="block" size={16} /> Turn off
                      </button>
                    ) : (
                      <button type="button" disabled={busy !== null} onClick={() => run(u, "enable")} className={button.smallPrimary}>
                        <Icon name="check" size={16} /> Turn on
                      </button>
                    ))}
                </span>
              </motion.li>
            );
          })}
        </AnimatePresence>
        {shown.length === 0 && <li className="p-8 text-center text-body-md text-text-secondary">No accounts match.</li>}
      </ul>
      <Dialog open={fresh !== null} title="New password" onClose={() => setFresh(null)}>
        {fresh && (
          <div className="flex flex-col gap-gutter-md">
            <p className="text-body-md text-on-surface">{fresh.name} can now sign in with this password.</p>
            <div className="p-3 rounded-xl bg-surface-subtle border border-outline-variant flex flex-col gap-1">
              <span className="font-label text-label-sm text-text-secondary">Temporary password (shown only once)</span>
              <code className="font-mono text-mono-md text-on-surface break-all select-all">{fresh.password}</code>
            </div>
            <p className="text-body-sm text-text-secondary">Share it securely. It must be changed at the next sign-in.</p>
            <div className="flex justify-end">
              <button type="button" onClick={() => setFresh(null)} className={button.primary}>
                Done
              </button>
            </div>
          </div>
        )}
      </Dialog>
      {node}
    </section>
  );
}
