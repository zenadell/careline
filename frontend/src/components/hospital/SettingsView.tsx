"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Dialog } from "@/components/ui/Dialog";
import { PageHeader } from "@/components/ui/PageHeader";
import { button, field } from "@/components/ui/button";
import { useToast } from "@/components/ui/useToast";
import type { BLanguage, BRole } from "@/lib/api/backend";
import { inviteStaff, saveFacilitySettings, updateStaff } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";
import { LANGUAGES, languageLabel } from "@/lib/api/map";
import type { FacilitySettings, StaffMember } from "@/lib/types";

export function SettingsView({
  staff,
  roles,
  settings,
  canManage,
  currentUserId,
}: {
  staff: StaffMember[];
  roles: { code: string; label: string }[];
  settings: FacilitySettings;
  canManage: boolean;
  currentUserId: string;
}) {
  const router = useRouter();
  const [inviteOpen, setInviteOpen] = useState(false);
  const [invited, setInvited] = useState<{ email: string; password: string | null; note: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const { toast, node } = useToast();
  const card = "cl-card";

  const change = async (s: StaffMember, input: { role?: BRole; is_active?: boolean }, done: string) => {
    setBusy(s.id);
    try {
      await updateStaff(s.id, input);
      toast(done);
      router.refresh();
    } catch (e) {
      toast(errorMessage(e), "error");
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <PageHeader
        title="Team & Facility Settings"
        description="Manage your facility's team and role-based access"
        actions={
          canManage && (
            <button type="button" onClick={() => setInviteOpen(true)} className={button.primary}>
              Add Team Member
            </button>
          )
        }
      />

      <section className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <div className="lg:col-span-7 flex flex-col gap-gutter-md">
          <article id="team" className={`${card} overflow-hidden`}>
            <header className="px-gutter-lg py-gutter-md border-b border-outline-variant flex items-center justify-between gap-2">
              <h2 className="font-headline text-headline-md text-on-surface">Healthcare Worker Accounts</h2>
              <span className="font-label text-label-sm text-text-secondary">{staff.length} people</span>
            </header>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead className="bg-surface-subtle border-b border-outline-variant">
                  <tr>
                    {["Staff Member", "Role & Permissions", "Status"].map((h) => (
                      <th key={h} scope="col" className="px-gutter-md py-2.5 font-label text-label-md text-on-surface">
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-outline-variant">
                  {staff.map((s) => {
                    const editable = canManage && s.id !== currentUserId;
                    return (
                      <tr key={s.id}>
                        <td className="px-gutter-md py-3">
                          <div className="font-label text-label-lg text-on-surface">{s.name}</div>
                          <div className="text-body-sm text-text-secondary">
                            {s.email}
                            {s.mfa ? " • 2-step sign-in on" : ""}
                          </div>
                        </td>
                        <td className="px-gutter-md py-3">
                          {editable ? (
                            <select
                              aria-label={`Role for ${s.name}`}
                              value={s.roleCode}
                              disabled={busy === s.id}
                              onChange={(e) => change(s, { role: e.target.value as BRole }, `${s.name} is now ${roles.find((r) => r.code === e.target.value)?.label}`)}
                              className={`${field} w-auto py-1`}
                            >
                              {roles.map((r) => (
                                <option key={r.code} value={r.code}>
                                  {r.label}
                                </option>
                              ))}
                            </select>
                          ) : (
                            <span className={`px-2.5 py-0.5 rounded-full text-label-sm font-label ${s.rolePrimary ? "bg-soft-blush text-on-soft-blush" : "bg-surface-subtle text-on-surface"}`}>{s.role}</span>
                          )}
                        </td>
                        <td className="px-gutter-md py-3">
                          <div className="flex items-center gap-3">
                            <span className={`text-body-sm font-semibold ${s.status === "Active" ? "text-on-success-container" : "text-on-warning-container"}`}>{s.status}</span>
                            {editable && (
                              <button
                                type="button"
                                disabled={busy === s.id}
                                onClick={() => change(s, { is_active: s.status !== "Active" }, s.status === "Active" ? `${s.name}'s access turned off` : `${s.name}'s access turned on`)}
                                className={button.small}
                              >
                                {s.status === "Active" ? "Turn off" : "Turn on"}
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </article>

          <article className={`${card} p-5 flex flex-col gap-3`}>
            <h2 className="font-headline text-headline-sm text-on-surface">Security &amp; Audit Information</h2>
            <p className="text-body-sm text-text-secondary">
              Patient phone numbers, addresses, call summaries and transcripts are encrypted at rest. Every view and change of patient data is written to the facility audit log.
            </p>
          </article>
        </div>

        <div className="lg:col-span-5 flex flex-col gap-gutter-md">
          <article id="facility" className={`${card} p-5 flex flex-col gap-gutter-md`}>
            <h2 className="font-headline text-headline-sm text-on-surface border-b border-outline-variant pb-2">Facility Profile &amp; Voice Config</h2>
            <dl className="flex flex-col gap-gutter-sm">
              {[
                ["Facility name", settings.facilityName],
                ...(canManage
                  ? []
                  : [
                      ["Follow-up call time", `${settings.checkinTime} WAT`],
                      ["Supported voice languages", settings.languages.map(languageLabel).join(", ")],
                      ["SMS escalation for urgent alerts", settings.smsEscalation ? "On" : "Off"],
                      ["Phone", settings.phone],
                      ["Address", settings.address],
                    ]),
              ].map(([k, v]) => (
                <div key={k}>
                  <dt className="font-label text-label-md text-text-secondary">{k}</dt>
                  <dd className="text-body-md text-on-surface">{v}</dd>
                </div>
              ))}
            </dl>
            {canManage && (
              <form
                className="flex flex-col gap-gutter-md"
                onSubmit={async (e) => {
                  e.preventDefault();
                  const f = new FormData(e.currentTarget);
                  setBusy("settings");
                  try {
                    await saveFacilitySettings({
                      checkin_time: String(f.get("checkin")),
                      languages: f.getAll("languages") as BLanguage[],
                      sms_escalation: f.get("sms") === "on",
                      phone: String(f.get("phone")).trim(),
                      address: String(f.get("address")).trim(),
                    });
                    toast("Facility settings saved");
                    router.refresh();
                  } catch (err) {
                    toast(errorMessage(err), "error");
                  } finally {
                    setBusy(null);
                  }
                }}
              >
                <label className="flex flex-col gap-1">
                  <span className="font-label text-label-md text-on-surface">Follow-up call time (WAT)</span>
                  <input name="checkin" type="time" min="07:00" max="20:00" required defaultValue={settings.checkinTime} className={field} />
                  <span className="text-body-sm text-text-secondary">Applies to calls scheduled from now on.</span>
                </label>
                <fieldset className="flex flex-col gap-1.5">
                  <legend className="font-label text-label-md text-on-surface mb-1">Supported voice languages</legend>
                  {LANGUAGES.map((l) => (
                    <label key={l.code} className="flex items-center gap-2 text-body-md text-on-surface">
                      <input type="checkbox" name="languages" value={l.code} defaultChecked={settings.languages.includes(l.code)} className="rounded text-primary" />
                      {l.label}
                    </label>
                  ))}
                </fieldset>
                <label className="flex items-center gap-2 text-body-md text-on-surface">
                  <input type="checkbox" name="sms" defaultChecked={settings.smsEscalation} className="rounded text-primary" />
                  SMS escalation for urgent alerts
                </label>
                <label className="flex flex-col gap-1">
                  <span className="font-label text-label-md text-on-surface">Phone</span>
                  <input name="phone" type="tel" required defaultValue={settings.phone} className={field} />
                </label>
                <label className="flex flex-col gap-1">
                  <span className="font-label text-label-md text-on-surface">Address</span>
                  <input name="address" required minLength={3} maxLength={300} defaultValue={settings.address} className={field} />
                </label>
                <button type="submit" disabled={busy === "settings"} className={`${button.primary} w-full py-2.5`}>
                  {busy === "settings" ? "Saving…" : "Save settings"}
                </button>
              </form>
            )}
          </article>
        </div>
      </section>

      <Dialog
        open={inviteOpen}
        title={invited ? "Team member added" : "Add team member"}
        onClose={() => {
          setInviteOpen(false);
          setInvited(null);
        }}
      >
        {invited ? (
          <div className="flex flex-col gap-gutter-md">
            <p className="text-body-md text-on-surface">{invited.email} can now sign in.</p>
            {invited.password && (
              <div className="p-3 rounded-xl bg-surface-subtle border border-outline-variant flex flex-col gap-1">
                <span className="font-label text-label-sm text-text-secondary">Temporary password (shown only once)</span>
                <code className="font-mono text-mono-md text-on-surface break-all select-all">{invited.password}</code>
              </div>
            )}
            <p className="text-body-sm text-text-secondary">{invited.note}</p>
            <div className="flex justify-end">
              <button
                type="button"
                onClick={() => {
                  setInviteOpen(false);
                  setInvited(null);
                }}
                className={button.primary}
              >
                Done
              </button>
            </div>
          </div>
        ) : (
          <form
            className="flex flex-col gap-gutter-md"
            onSubmit={async (e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              const email = String(f.get("email")).trim();
              setBusy("invite");
              try {
                const res = await inviteStaff({ full_name: String(f.get("name")).trim(), email, role: String(f.get("role")) as BRole });
                setInvited({ email, password: res.temporary_password, note: res.note });
                router.refresh();
              } catch (err) {
                toast(errorMessage(err), "error");
              } finally {
                setBusy(null);
              }
            }}
          >
            <label className="flex flex-col gap-1">
              <span className="font-label text-label-md text-on-surface">Full name</span>
              <input name="name" required minLength={2} maxLength={200} className={field} />
            </label>
            <label className="flex flex-col gap-1">
              <span className="font-label text-label-md text-on-surface">Work email</span>
              <input name="email" type="email" required className={field} />
            </label>
            <label className="flex flex-col gap-1">
              <span className="font-label text-label-md text-on-surface">Role</span>
              <select name="role" defaultValue="nurse" className={field}>
                {roles.map((r) => (
                  <option key={r.code} value={r.code}>
                    {r.label}
                  </option>
                ))}
              </select>
            </label>
            <div className="flex justify-end gap-gutter-sm">
              <button type="button" onClick={() => setInviteOpen(false)} className={button.secondary}>
                Cancel
              </button>
              <button type="submit" disabled={busy === "invite"} className={button.primary}>
                {busy === "invite" ? "Adding…" : "Add team member"}
              </button>
            </div>
          </form>
        )}
      </Dialog>
      {node}
    </>
  );
}
