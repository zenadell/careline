"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import QRCode from "qrcode";
import { Icon } from "@/components/ui/Icon";
import { AuthButton, AuthField } from "./AuthField";
import { call } from "@/lib/api/client-http";
import { changePassword, mfaEnable, mfaSetup, verifyMfa } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";
import type { BLoginResult } from "@/lib/api/backend";

type Step = "credentials" | "setup" | "mfa" | "password";

/** Scannable QR code for an authenticator app (drawn in the browser; the secret never leaves the page). */
function MfaQr({ uri }: { uri: string }) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    QRCode.toDataURL(uri, { margin: 1, width: 360, color: { dark: "#2a0712", light: "#ffffff" } }).then(setSrc, () => setSrc(null));
  }, [uri]);
  return (
    <div className="mx-auto w-44 h-44 rounded-2xl border border-outline-variant bg-white p-2 flex items-center justify-center">
      {/* eslint-disable-next-line @next/next/no-img-element -- a data: URL drawn in the browser */}
      {src ? <img src={src} alt="QR code to add CareLine to your authenticator app" className="w-full h-full" /> : <span className="w-full h-full rounded-xl bg-surface-subtle animate-pulse" />}
    </div>
  );
}

/**
 * Staff sign-in: email + password, then (first time, admins) setting up an authenticator app,
 * then a 6-digit code if 2-step sign-in is on, then a new password if one is due.
 */
export function StaffLogin({
  next,
  reason,
  facilityId,
  initialStep,
  portal = "hospital",
}: {
  next: string;
  reason?: string;
  facilityId?: string;
  initialStep?: Step;
  portal?: "hospital" | "admin";
}) {
  const router = useRouter();
  const [step, setStep] = useState<Step>(initialStep ?? "credentials");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [mustChange, setMustChange] = useState(initialStep === "password");
  const [currentPw, setCurrentPw] = useState("");
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);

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

  return (
    <div className="w-full flex flex-col gap-5">
      {step !== "credentials" && (
        <header className="flex items-start gap-3 rounded-2xl bg-soft-blush/60 p-3.5">
          <span className="w-10 h-10 rounded-xl bg-primary text-on-primary flex items-center justify-center shrink-0">
            <Icon name={step === "setup" ? "qr_code_2" : step === "mfa" ? "pin" : "password"} size={20} />
          </span>
          <span>
            <span className="block font-label text-label-lg text-on-surface">{step === "setup" ? "Set up 2-step sign-in" : step === "mfa" ? "Enter your code" : "Choose a new password"}</span>
            <span className="block text-body-sm text-text-secondary">
              {step === "setup"
                ? "Scan this with Google Authenticator, Microsoft Authenticator or similar, then type the 6-digit code it shows."
                : step === "mfa"
                  ? "Open your authenticator app and type the 6-digit code for CareLine."
                  : "Your password must be changed before you continue."}
            </span>
          </span>
        </header>
      )}

      {(error || (reason && step === "credentials")) && (
        <p role="alert" className={`p-3 rounded-2xl text-body-sm ${error ? "bg-critical-container text-on-critical-container" : "bg-soft-blush text-on-soft-blush"}`}>
          {error ?? reason}
        </p>
      )}

      {step === "credentials" && (
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            const email = String(f.get("email")).trim();
            const password = String(f.get("password"));
            attempt(async () => {
              const res = await call<BLoginResult>("POST", "/auth/login", { email, password, portal, ...(facilityId && portal === "hospital" ? { hospital_id: facilityId } : {}) });
              setCurrentPw(password);
              setMustChange(res.must_change_password);
              if (res.mfa_setup_required) {
                setSetup(await mfaSetup());
                setStep("setup");
              } else if (res.mfa_required) setStep("mfa");
              else if (res.must_change_password) setStep("password");
              else finish();
            });
          }}
        >
          <AuthField name="email" type="email" label="Work email" required autoComplete="username" autoFocus />
          <div className="flex flex-col gap-2">
            <AuthField name="password" type="password" label="Password" required autoComplete="current-password" />
            <details className="self-end text-right group">
              <summary className="list-none cursor-pointer text-body-sm text-text-secondary hover:text-primary [&::-webkit-details-marker]:hidden">Forgot password?</summary>
              <p className="mt-1 max-w-64 text-body-sm text-text-secondary">
                {portal === "admin" ? "Another CareLine admin can give you a new password." : "Your facility admin can give you a new password in Team & Settings. If you are the facility admin, ask the CareLine team."} It also unlocks you after too many wrong tries.
              </p>
            </details>
          </div>
          <AuthButton busy={busy} icon="login">
            {busy ? "Signing in…" : "Login"}
          </AuthButton>
        </form>
      )}

      {step === "setup" && setup && (
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            const code = String(new FormData(e.currentTarget).get("code")).replace(/\D/g, "");
            attempt(async () => {
              await mfaEnable(code);
              if (mustChange) setStep("password");
              else finish();
            });
          }}
        >
          <MfaQr uri={setup.otpauth_uri} />
          <details className="rounded-2xl bg-surface-subtle px-3 py-2 text-body-sm text-text-secondary">
            <summary className="cursor-pointer font-label text-label-md text-on-surface">Can&apos;t scan? Type this key instead</summary>
            <code className="mt-1 block break-all font-mono text-mono-sm text-on-surface select-all">{setup.secret}</code>
          </details>
          <AuthField name="code" label="6-digit code" code inputMode="numeric" autoComplete="one-time-code" pattern="\d{6}" maxLength={6} required autoFocus />
          <AuthButton busy={busy} icon="verified_user">
            {busy ? "Checking…" : "Turn on and continue"}
          </AuthButton>
        </form>
      )}

      {step === "mfa" && (
        <form
          className="flex flex-col gap-4"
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
          <AuthField name="code" label="6-digit code" code inputMode="numeric" autoComplete="one-time-code" pattern="\d{6}" maxLength={6} required autoFocus />
          <AuthButton busy={busy} icon="arrow_forward">
            {busy ? "Checking…" : "Continue"}
          </AuthButton>
        </form>
      )}

      {step === "password" && (
        <form
          className="flex flex-col gap-4"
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
            <AuthField name="current" type="password" label="Current (temporary) password" required autoComplete="current-password" />
          )}
          <AuthField name="new" type="password" label="New password" required minLength={12} autoComplete="new-password" hint="At least 12 characters, with 3 of: lowercase, uppercase, number, symbol." />
          <AuthField name="confirm" type="password" label="Type it again" required minLength={12} autoComplete="new-password" />
          <AuthButton busy={busy} icon="check">
            {busy ? "Saving…" : "Save and continue"}
          </AuthButton>
        </form>
      )}
    </div>
  );
}
