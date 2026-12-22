"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { button, field } from "@/components/ui/button";
import { call } from "@/lib/api/client-http";
import { changePassword, verifyMfa } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";
import type { BLoginResult } from "@/lib/api/backend";

type Step = "credentials" | "mfa" | "password";

/** Staff sign-in: email + password, then a 6-digit code if 2-step sign-in is on, then a new password if one is due. */
export function StaffLogin({ next, reason, facilityId, initialStep }: { next: string; reason?: string; facilityId?: string; initialStep?: Step }) {
  const router = useRouter();
  const [step, setStep] = useState<Step>(initialStep ?? "credentials");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [mustChange, setMustChange] = useState(initialStep === "password");
  const [currentPw, setCurrentPw] = useState("");

  const finish = () => {
    router.replace(next);
    router.refresh();
  };

  const attempt = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const label = "font-label text-label-md text-on-surface";

  return (
    <div className="w-full max-w-sm bg-surface-card border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-md">
      <header className="flex flex-col gap-1">
        <h1 className="font-headline text-headline-md text-on-surface">
          {step === "credentials" ? "Staff sign in" : step === "mfa" ? "Enter your code" : "Choose a new password"}
        </h1>
        <p className="text-body-sm text-text-secondary">
          {step === "credentials"
            ? "For nurses, midwives, doctors and facility admins."
            : step === "mfa"
              ? "Open your authenticator app and type the 6-digit code for CareLine."
              : "Your password must be changed before you continue."}
        </p>
      </header>

      {(error || (reason && step === "credentials")) && (
        <p role="alert" className={`p-3 rounded text-body-sm ${error ? "bg-critical-container text-on-critical-container" : "bg-soft-blush text-on-soft-blush"}`}>
          {error ?? reason}
        </p>
      )}

      {step === "credentials" && (
        <form
          className="flex flex-col gap-gutter-md"
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            const email = String(f.get("email")).trim();
            const password = String(f.get("password"));
            attempt(async () => {
              const res = await call<BLoginResult>("POST", "/auth/login", { email, password, portal: "hospital", ...(facilityId ? { hospital_id: facilityId } : {}) });
              setCurrentPw(password);
              setMustChange(res.must_change_password);
              if (res.mfa_required) setStep("mfa");
              else if (res.must_change_password) setStep("password");
              else finish();
            });
          }}
        >
          <label className="flex flex-col gap-1">
            <span className={label}>Work email</span>
            <input name="email" type="email" required autoComplete="username" autoFocus className={field} />
          </label>
          <label className="flex flex-col gap-1">
            <span className={label}>Password</span>
            <input name="password" type="password" required autoComplete="current-password" className={field} />
          </label>
          <button type="submit" disabled={busy} className={`${button.primary} w-full py-2.5`}>
            <Icon name="login" size={18} />
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>
      )}

      {step === "mfa" && (
        <form
          className="flex flex-col gap-gutter-md"
          onSubmit={(e) => {
            e.preventDefault();
            const code = String(new FormData(e.currentTarget).get("code")).replace(/\D/g, "");
            attempt(async () => {
              await verifyMfa(code);
              if (mustChange) setStep("password");
              else finish();
            });
          }}
        >
          <label className="flex flex-col gap-1">
            <span className={label}>6-digit code</span>
            <input name="code" inputMode="numeric" autoComplete="one-time-code" pattern="\d{6}" maxLength={6} required autoFocus className={`${field} font-mono tracking-[0.4em] text-center`} />
          </label>
          <button type="submit" disabled={busy} className={`${button.primary} w-full py-2.5`}>
            {busy ? "Checking…" : "Continue"}
          </button>
        </form>
      )}

      {step === "password" && (
        <form
          className="flex flex-col gap-gutter-md"
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            const current = currentPw || String(f.get("current") ?? "");
            const pw = String(f.get("new"));
            if (pw !== String(f.get("confirm"))) {
              setError("The two new passwords do not match.");
              return;
            }
            attempt(async () => {
              await changePassword(current, pw);
              finish();
            });
          }}
        >
          {!currentPw && (
            <label className="flex flex-col gap-1">
              <span className={label}>Current (temporary) password</span>
              <input name="current" type="password" required autoComplete="current-password" className={field} />
            </label>
          )}
          <label className="flex flex-col gap-1">
            <span className={label}>New password</span>
            <input name="new" type="password" required minLength={12} autoComplete="new-password" className={field} />
            <span className="text-body-sm text-text-secondary">At least 12 characters, with 3 of: lowercase, uppercase, number, symbol.</span>
          </label>
          <label className="flex flex-col gap-1">
            <span className={label}>Type it again</span>
            <input name="confirm" type="password" required minLength={12} autoComplete="new-password" className={field} />
          </label>
          <button type="submit" disabled={busy} className={`${button.primary} w-full py-2.5`}>
            {busy ? "Saving…" : "Save and continue"}
          </button>
        </form>
      )}
    </div>
  );
}
