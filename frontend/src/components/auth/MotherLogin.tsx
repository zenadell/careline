"use client";

import { AnimatePresence, motion } from "motion/react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { requestOtp, verifyOtp } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";

const input =
  "w-full min-h-14 rounded-[20px] border border-outline-variant bg-surface-card px-gutter-md text-body-lg text-on-surface placeholder:text-text-secondary focus:border-primary focus:ring-2 focus:ring-primary/20 focus:outline-none";
const primary =
  "w-full min-h-14 rounded-full bg-primary text-on-primary flex items-center justify-center gap-2 font-label text-label-lg disabled:opacity-60 hover:bg-secondary-berry transition-colors";

/** Mother sign-in with a one-time code sent to her phone (POST /mother/otp/request, /verify). */
export function MotherLogin({ next, reason }: { next: string; reason?: string }) {
  const router = useRouter();
  const [phone, setPhone] = useState("");
  const [sent, setSent] = useState<{ message: string; devCode?: string } | null>(null);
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

  return (
    <div className="w-full max-w-md bg-surface-card rounded-[32px] p-gutter-lg cl-soft-shadow border border-outline-variant/60 flex flex-col gap-gutter-md">
      {(error || (reason && !sent)) && (
        <p role="alert" className={`p-3 rounded-[20px] text-body-md ${error ? "bg-critical-container text-on-critical-container" : "bg-rose-soft text-dark-wine"}`}>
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
            className="flex flex-col gap-gutter-md"
            onSubmit={(e) => {
              e.preventDefault();
              run(async () => {
                const res = await requestOtp(phone.trim());
                setSent({ message: res.message, devCode: res.dev_code });
              });
            }}
          >
            <label className="flex flex-col gap-2">
              <span className="font-label text-label-lg text-dark-wine">Your phone number</span>
              <input value={phone} onChange={(e) => setPhone(e.target.value)} type="tel" inputMode="tel" autoComplete="tel" required placeholder="0803 000 0000" className={`${input} font-mono`} />
              <span className="text-body-sm text-text-secondary">Use the number your clinic registered. We&apos;ll send you a 6-digit code.</span>
            </label>
            <button type="submit" disabled={busy} className={primary}>
              <i className="bi bi-chat-heart-fill" aria-hidden="true" />
              {busy ? "Sending…" : "Send me a code"}
            </button>
          </motion.form>
        ) : (
          <motion.form
            key="code"
            initial={{ opacity: 0, x: 16 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: 16 }}
            className="flex flex-col gap-gutter-md"
            onSubmit={(e) => {
              e.preventDefault();
              run(async () => {
                await verifyOtp(phone.trim(), code.replace(/\D/g, ""));
                router.replace(next);
                router.refresh();
              });
            }}
          >
            <p className="text-body-md text-on-surface">{sent.message}</p>
            {sent.devCode && (
              <p className="p-3 rounded-[20px] bg-peach-soft text-on-surface text-body-sm">
                Test mode — your code is <strong className="font-mono text-mono-md">{sent.devCode}</strong>. Real phones get it by SMS.
              </p>
            )}
            <label className="flex flex-col gap-2">
              <span className="font-label text-label-lg text-dark-wine">6-digit code</span>
              <input
                value={code}
                onChange={(e) => setCode(e.target.value)}
                inputMode="numeric"
                autoComplete="one-time-code"
                pattern="\d{6}"
                maxLength={6}
                required
                autoFocus
                className={`${input} font-mono tracking-[0.5em] text-center`}
              />
            </label>
            <button type="submit" disabled={busy} className={primary}>
              <i className="bi bi-unlock-fill" aria-hidden="true" />
              {busy ? "Checking…" : "Open my CareLine"}
            </button>
            <button type="button" onClick={() => { setSent(null); setCode(""); setError(null); }} className="font-label text-label-md text-primary self-center">
              Use a different number
            </button>
          </motion.form>
        )}
      </AnimatePresence>
    </div>
  );
}
