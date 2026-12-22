"use client";

import { motion } from "motion/react";
import Link from "next/link";
import { useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { button, field } from "@/components/ui/button";
import { registerFacility } from "@/lib/api/actions";
import { ApiError, errorMessage } from "@/lib/api/errors";

const TYPES = [
  ["primary_health_centre", "Primary health centre"],
  ["general_hospital", "General hospital"],
  ["teaching_hospital", "Teaching hospital"],
  ["private_hospital", "Private hospital"],
  ["maternity_home", "Maternity home"],
  ["other", "Other"],
] as const;

/** Public sign-up: creates a facility that waits for a CareLine admin to approve it. */
export function FacilitySignup() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [done, setDone] = useState<string | null>(null);

  const label = "font-label text-label-md text-on-surface";
  const err = (k: string) => fields[k] && <span className="text-body-sm text-critical">{fields[k]}</span>;

  if (done)
    return (
      <motion.div initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} className="w-full max-w-md cl-card p-8 flex flex-col items-center gap-4 text-center">
        <span className="w-16 h-16 rounded-full bg-success-container text-success flex items-center justify-center cl-pop">
          <Icon name="task_alt" size={34} />
        </span>
        <h1 className="font-headline text-[22px] text-on-surface">Request sent</h1>
        <p className="text-body-md text-text-secondary">
          <strong className="text-on-surface">{done}</strong> is waiting for approval by the CareLine team. Once approved, sign in with the admin email and password you just chose.
        </p>
        <Link href="/login" className={button.primary}>
          Go to sign in
        </Link>
      </motion.div>
    );

  return (
    <form
      className="w-full max-w-2xl cl-card p-6 sm:p-8 flex flex-col gap-6"
      onSubmit={async (e) => {
        e.preventDefault();
        const f = new FormData(e.currentTarget);
        const v = (k: string) => String(f.get(k) ?? "").trim();
        if (String(f.get("admin_password")) !== String(f.get("confirm"))) {
          setFields({ confirm: "The two passwords do not match." });
          return;
        }
        setBusy(true);
        setError(null);
        setFields({});
        try {
          await registerFacility({
            name: v("name"),
            facility_type: v("facility_type"),
            address: v("address"),
            state: v("state"),
            lga: v("lga"),
            phone: v("phone"),
            email: v("email"),
            admin_full_name: v("admin_full_name"),
            admin_email: v("admin_email"),
            admin_password: String(f.get("admin_password")),
          });
          setDone(v("name"));
        } catch (x) {
          if (x instanceof ApiError && x.fields.length) setFields(Object.fromEntries(x.fields.map((f) => [f.field.split(".").pop() ?? f.field, f.message])));
          setError(errorMessage(x));
        } finally {
          setBusy(false);
        }
      }}
    >
      <header className="flex flex-col gap-1">
        <h1 className="font-headline text-[22px] leading-7 text-on-surface">Register your facility</h1>
        <p className="text-body-sm text-text-secondary">Bring CareLine voice follow-up to your mothers. A CareLine admin reviews every request before it goes live.</p>
      </header>

      {error && (
        <p role="alert" className="p-3 rounded-xl bg-critical-container text-on-critical-container text-body-sm">
          {error}
        </p>
      )}

      <fieldset className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <legend className="mb-3 flex items-center gap-2 font-label text-label-sm uppercase tracking-wide text-text-secondary">
          <Icon name="local_hospital" size={16} /> Facility
        </legend>
        <label className="flex flex-col gap-1 sm:col-span-2">
          <span className={label}>Facility name</span>
          <input name="name" required minLength={3} className={field} />
          {err("name")}
        </label>
        <label className="flex flex-col gap-1">
          <span className={label}>Type</span>
          <select name="facility_type" required defaultValue="primary_health_centre" className={field}>
            {TYPES.map(([c, l]) => (
              <option key={c} value={c}>
                {l}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1">
          <span className={label}>Phone</span>
          <input name="phone" type="tel" required placeholder="0803 123 4567" className={field} />
          {err("phone")}
        </label>
        <label className="flex flex-col gap-1 sm:col-span-2">
          <span className={label}>Address</span>
          <input name="address" required minLength={3} className={field} />
          {err("address")}
        </label>
        <label className="flex flex-col gap-1">
          <span className={label}>State</span>
          <input name="state" required minLength={2} className={field} />
          {err("state")}
        </label>
        <label className="flex flex-col gap-1">
          <span className={label}>LGA</span>
          <input name="lga" required className={field} />
          {err("lga")}
        </label>
        <label className="flex flex-col gap-1 sm:col-span-2">
          <span className={label}>Facility email</span>
          <input name="email" type="email" required className={field} />
          {err("email")}
        </label>
      </fieldset>

      <fieldset className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <legend className="mb-3 flex items-center gap-2 font-label text-label-sm uppercase tracking-wide text-text-secondary">
          <Icon name="admin_panel_settings" size={16} /> Your admin account
        </legend>
        <label className="flex flex-col gap-1">
          <span className={label}>Full name</span>
          <input name="admin_full_name" required autoComplete="name" className={field} />
          {err("admin_full_name")}
        </label>
        <label className="flex flex-col gap-1">
          <span className={label}>Work email</span>
          <input name="admin_email" type="email" required autoComplete="username" className={field} />
          {err("admin_email")}
        </label>
        <label className="flex flex-col gap-1">
          <span className={label}>Password</span>
          <input name="admin_password" type="password" required minLength={12} autoComplete="new-password" className={field} />
          {err("admin_password")}
        </label>
        <label className="flex flex-col gap-1">
          <span className={label}>Type it again</span>
          <input name="confirm" type="password" required minLength={12} autoComplete="new-password" className={field} />
          {err("confirm")}
        </label>
        <p className="sm:col-span-2 -mt-2 text-body-sm text-text-secondary">At least 12 characters, with 3 of: lowercase, uppercase, number, symbol.</p>
      </fieldset>

      <button type="submit" disabled={busy} className={`${button.primary} py-2.5 sm:self-end`}>
        <Icon name={busy ? "progress_activity" : "send"} size={18} className={busy ? "animate-spin" : ""} />
        {busy ? "Sending…" : "Send for approval"}
      </button>
    </form>
  );
}
