"use client";

import { motion } from "motion/react";
import Link from "next/link";
import { useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { button, field } from "@/components/ui/button";
import { AuthButton, AuthField } from "./AuthField";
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

  const err = (k: string) => fields[k] || undefined;

  if (done)
    return (
      <motion.div initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} className="w-full flex flex-col items-center gap-4 text-center py-4">
        <span className="w-16 h-16 rounded-full bg-success-container text-success flex items-center justify-center cl-pop">
          <Icon name="task_alt" size={34} />
        </span>
        <h2 className="font-headline text-[22px] text-on-surface">Request sent</h2>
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
      className="w-full flex flex-col gap-6"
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
      {error && (
        <p role="alert" className="p-3 rounded-2xl bg-critical-container text-on-critical-container text-body-sm">
          {error}
        </p>
      )}

      <fieldset className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <legend className="mb-3 flex items-center gap-2 font-label text-label-sm uppercase tracking-wide text-text-secondary">
          <span className="w-6 h-6 rounded-full bg-primary text-on-primary text-[11px] flex items-center justify-center">1</span> Facility
        </legend>
        <AuthField name="name" label="Facility name" required minLength={3} error={err("name")} className="sm:col-span-2" />
        <label className="relative flex flex-col">
          <span className="pointer-events-none absolute left-4 top-2 text-[11px] font-label text-text-secondary">Type</span>
          <select name="facility_type" required defaultValue="primary_health_centre" className={`${field} h-14 rounded-2xl border-transparent bg-surface-subtle pt-5 pb-1.5 px-4 focus:bg-surface-card`}>
            {TYPES.map(([c, l]) => (
              <option key={c} value={c}>
                {l}
              </option>
            ))}
          </select>
        </label>
        <AuthField name="phone" type="tel" label="Phone" required error={err("phone")} />
        <AuthField name="address" label="Address" required minLength={3} error={err("address")} className="sm:col-span-2" />
        <AuthField name="state" label="State" required minLength={2} error={err("state")} />
        <AuthField name="lga" label="LGA" required error={err("lga")} />
        <AuthField name="email" type="email" label="Facility email" required error={err("email")} className="sm:col-span-2" />
      </fieldset>

      <fieldset className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <legend className="mb-3 flex items-center gap-2 font-label text-label-sm uppercase tracking-wide text-text-secondary">
          <span className="w-6 h-6 rounded-full bg-primary text-on-primary text-[11px] flex items-center justify-center">2</span> Your admin account
        </legend>
        <AuthField name="admin_full_name" label="Full name" required autoComplete="name" error={err("admin_full_name")} />
        <AuthField name="admin_email" type="email" label="Work email" required autoComplete="username" error={err("admin_email")} />
        <AuthField name="admin_password" type="password" label="Password" required minLength={12} autoComplete="new-password" error={err("admin_password")} />
        <AuthField name="confirm" type="password" label="Type it again" required minLength={12} autoComplete="new-password" error={err("confirm")} />
        <p className="sm:col-span-2 px-1 text-body-sm text-text-secondary">At least 12 characters, with 3 of: lowercase, uppercase, number, symbol.</p>
      </fieldset>

      <AuthButton busy={busy} icon="send">
        {busy ? "Sending…" : "Send for approval"}
      </AuthButton>
    </form>
  );
}
