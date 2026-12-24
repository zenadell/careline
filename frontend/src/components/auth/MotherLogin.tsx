"use client";

import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { requestOtp, verifyOtp, type PhonePortal } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";
import { AuthButton, AuthField } from "./AuthField";
import { openFresh } from "@/lib/openFresh";

/** Sign-in with a phone number and the code from the clinic, or by SMS if the platform sends them. For mothers and their family. */
export function MotherLogin({ next, reason, portal = "mother" }: { next: string; reason?: string; portal?: PhonePortal }) {
  const [phone, setPhone] = useState("");
  const [sent, setSent] = useState<{ message: string; bySms: boolean; again: number } | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async (fn: () => Promise<void>) => {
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

  const ask = (again: number) =>
    run(async () => {
      const res = await requestOtp(portal, phone.trim());
      setSent({ message: res.message, bySms: res.by_sms, again });
    });

  return (
    <div className="w-full flex flex-col gap-4">
      {(error || (reason && !sent)) && (
        <p role="alert" className={`p-3 rounded-2xl text-body-md ${error ? "bg-critical-container text-on-critical-container" : "bg-rose-soft text-dark-wine"}`}>
          {error ?? reason}
        </p>
      )}
      <AnimatePresence mode="wait" initial={false}>
        {!sent ? (
          <motion.form
            key="phone"
            initial={{ opacity: 0, x: -16 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: -16 }}
            className="flex flex-col gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              ask(0);
            }}
          >
            <AuthField
              label="Your phone number"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              type="tel"
              inputMode="tel"
              autoComplete="tel"
              required
              autoFocus
              hint="The number your clinic calls you on."
            />
            <AuthButton busy={busy} icon="arrow_forward">
              {busy ? "One moment…" : "Continue"}
            </AuthButton>
          </motion.form>
        ) : (
          <motion.form
            key="code"
            initial={{ opacity: 0, x: 16 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: 16 }}
            className="flex flex-col gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              run(async () => {
                await verifyOtp(portal, phone.trim(), code.replace(/\D/g, ""));
                await openFresh(next);
              });
            }}
          >
            <p className="text-body-md text-on-surface">{sent.message}</p>
            <AuthField
              label="6-digit code"
              code
              value={code}
              onChange={(e) => setCode(e.target.value)}
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="\d{6}"
              maxLength={6}
              required
              autoFocus
            />
            <AuthButton busy={busy} icon="lock_open">
              {busy ? "Checking…" : "Open my CareLine"}
            </AuthButton>
            {sent.bySms && (
              <p className="text-body-sm text-text-secondary text-center">
                No SMS after a minute?{" "}
                {sent.again < 2 ? (
                  <button type="button" disabled={busy} onClick={() => { setCode(""); ask(sent.again + 1); }} className="font-label text-primary">
                    Send it again
                  </button>
                ) : (
                  "Your clinic can give you a code."
                )}
              </p>
            )}
            <button type="button" onClick={() => { setSent(null); setCode(""); setError(null); }} className="font-label text-label-md text-primary self-center">
              Use a different number
            </button>
          </motion.form>
        )}
      </AnimatePresence>
    </div>
  );
}
