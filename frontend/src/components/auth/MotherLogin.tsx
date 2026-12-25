"use client";

import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { getClinics, requestOtp, signUpMother, verifyOtp, type PhonePortal } from "@/lib/api/actions";
import { ApiError, errorMessage } from "@/lib/api/errors";
import { openFresh } from "@/lib/openFresh";
import { AuthButton, AuthField, AuthSelect } from "./AuthField";
import { useStraightIn } from "./useStraightIn";

const RELATIONS = ["Husband", "Mother", "Sister", "Brother", "Friend", "Neighbour", "Other"];
const SEND_AGAIN_AFTER = 30; // seconds

type Details = { full_name: string; clinic_id: string; contact_name: string; relationship: string; contact_phone: string; agrees: boolean };
const EMPTY: Details = { full_name: "", clinic_id: "", contact_name: "", relationship: "", contact_phone: "", agrees: false };

/** The ten digits after the 0 or +234. Empty when it is no Nigerian mobile number. */
const mobile = (phone: string) => /^(?:234)?0?([789]\d{9})$/.exec(phone.replace(/\D/g, ""))?.[1] ?? "";
const NO_NUMBER = "Type your whole number, like 0803 123 4567.";

/** The number she typed goes with her from signing in to making an account, and back. Never in the address of the page. */
const typed = { phone: "" };

/**
 * Signing in with a phone number and the code that comes to it by SMS, for mothers and for their family. Only a number that has an account
 * can sign in. A mother makes hers on the sign-up page (`isNew`): first the form, then the code, and she is signed in.
 */
export function MotherLogin({ next, reason, portal = "mother", isNew = false }: { next: string; reason?: string; portal?: PhonePortal; isNew?: boolean }) {
  useStraightIn(portal);
  const [step, setStep] = useState<"start" | "code" | "details">("start");
  const [phone, setPhone] = useState(() => (portal === "mother" ? typed.phone : ""));
  const [details, setDetails] = useState(EMPTY);
  const [sent, setSent] = useState({ message: "", at: 0 });
  const [code, setCode] = useState("");
  const [proof, setProof] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [elsewhere, setElsewhere] = useState(false); // this number belongs on the other page: signing in, or making an account

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    setElsewhere(false);
    try {
      await fn();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const ask = () =>
    run(async () => {
      if (!mobile(phone)) throw new ApiError(422, NO_NUMBER);
      if (isNew) check(details, phone);
      typed.phone = phone;
      const res = await requestOtp(portal, phone.trim(), isNew).catch((e) => {
        setElsewhere(portal === "mother" && e instanceof ApiError && e.status === (isNew ? 409 : 404));
        throw e;
      });
      setCode("");
      setSent({ message: res.message, at: Date.now() });
      setStep("code");
    });

  const makeAccount = async (theProof: string) => {
    const { contact_name, contact_phone, relationship, full_name, clinic_id } = details;
    await signUpMother({
      phone: phone.trim(), proof: theProof, full_name, clinic_id, agrees: true,
      contact: { name: contact_name, relationship: relationship.toLowerCase(), phone: contact_phone },
    });
    await openFresh(next);
  };

  const enter = () =>
    run(async () => {
      const res = await verifyOtp(portal, phone.trim(), code.replace(/\D/g, ""));
      if (res.account) return void (await openFresh(next));
      setProof(res.proof);
      setStep("details"); // if her account cannot be made now, she corrects the form and needs no second code
      if (isNew) await makeAccount(res.proof);
    });

  const other = isNew ? "/mother/login" : "/mother/signup";
  const slide = { initial: { opacity: 0, x: 16 }, animate: { opacity: 1, x: 0 }, exit: { opacity: 0, x: -16 }, className: "flex flex-col gap-4" };
  const phoneField = (
    <AuthField
      label="Your phone number"
      name="phone"
      value={phone}
      onChange={(e) => setPhone(e.target.value)}
      type="tel"
      inputMode="tel"
      autoComplete="tel"
      required
      autoFocus={!isNew}
      hint="We send a code to this phone by SMS."
    />
  );

  return (
    <div className="w-full flex flex-col gap-4">
      {(error || (reason && step === "start")) && (
        <p role="alert" ref={(el) => { if (error) el?.scrollIntoView({ block: "center" }); }} className={`p-3 rounded-2xl text-body-md ${error ? "bg-critical-container text-on-critical-container" : "bg-rose-soft text-dark-wine"}`}>
          {error ?? reason}
          {error && elsewhere && (
            <Link href={other} className="mt-3 flex min-h-11 items-center justify-center rounded-xl bg-primary px-4 font-label text-label-md text-on-primary">
              {isNew ? "Sign in" : "Create my account"}
            </Link>
          )}
        </p>
      )}
      <AnimatePresence mode="wait" initial={false}>
        {step === "start" && (
          <motion.form key="start" {...slide} onSubmit={(e) => { e.preventDefault(); ask(); }}>
            {isNew ? <DetailFields value={details} onChange={setDetails} phoneField={phoneField} /> : phoneField}
            <AuthButton busy={busy} icon="sms">{busy ? "Sending…" : "Send me a code"}</AuthButton>
            {portal === "mother" && (
              <p className="text-body-md text-text-secondary text-center">
                {isNew ? "Already have an account? " : "New to CareLine? "}
                <Link href={other} onClick={() => { typed.phone = phone; }} className="font-semibold text-primary underline-offset-4 hover:underline">
                  {isNew ? "Sign in" : "Create your account"}
                </Link>
              </p>
            )}
          </motion.form>
        )}

        {step === "code" && (
          <motion.form key="code" {...slide} onSubmit={(e) => { e.preventDefault(); enter(); }}>
            <p className="text-body-md text-on-surface">
              {sent.message} <span className="whitespace-nowrap font-semibold">{phone}</span>
            </p>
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
            <AuthButton busy={busy} icon="lock_open">{busy ? "One moment…" : isNew ? "Create my account" : "Sign in"}</AuthButton>
            <div className="flex items-center justify-between gap-3">
              <button type="button" onClick={() => { setStep("start"); setError(null); }} className="font-label text-label-md text-primary min-h-11">
                Change number
              </button>
              <SendAgain key={sent.at} busy={busy} onSend={ask} />
            </div>
          </motion.form>
        )}

        {step === "details" && (
          <motion.form
            key="details"
            {...slide}
            onSubmit={(e) => {
              e.preventDefault();
              run(async () => {
                check(details, phone);
                await makeAccount(proof);
              });
            }}
          >
            <DetailFields value={details} onChange={setDetails} />
            <AuthButton busy={busy} icon="arrow_forward">{busy ? "One moment…" : "Create my account"}</AuthButton>
          </motion.form>
        )}
      </AnimatePresence>
    </div>
  );
}

/** Before the SMS goes out, so that no code is wasted on a form that cannot be right. The backend checks it all again. */
function check(d: Details, phone: string) {
  if (d.full_name.trim().split(/\s+/).length < 2) throw new ApiError(422, "Type your first name and your last name.");
  if (!mobile(d.contact_phone)) throw new ApiError(422, "Check the phone number of your contact person.");
  if (mobile(d.contact_phone) === mobile(phone)) throw new ApiError(422, "Your contact person needs a different phone number from yours.");
}

function DetailFields({ value, onChange, phoneField }: { value: Details; onChange: (d: Details) => void; phoneField?: React.ReactNode }) {
  const [clinics, setClinics] = useState<{ id: string; name: string; area: string }[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    getClinics().then(setClinics, () => setFailed(true));
  }, []);
  const set = (k: keyof Details) => (e: { target: { value: string } }) => onChange({ ...value, [k]: e.target.value });

  return (
    <>
      <AuthField label="Your full name" name="full_name" value={value.full_name} onChange={set("full_name")} autoComplete="name" required minLength={3} maxLength={200} />
      {phoneField}
      <AuthSelect label="Your clinic" name="clinic_id" value={value.clinic_id} onChange={set("clinic_id")} required error={failed ? "We could not load the clinics. Open this page again." : undefined}>
        <option value="" disabled>{clinics || failed ? "" : "Loading…"}</option>
        {clinics?.map((c) => <option key={c.id} value={c.id}>{c.area ? `${c.name} (${c.area})` : c.name}</option>)}
      </AuthSelect>

      <fieldset className="flex flex-col gap-4 pt-1">
        <legend className="mb-3 text-body-md text-on-surface">
          <strong>Who should we call if you need help?</strong>
          <span className="block text-body-sm text-text-secondary">Your husband, or somebody close to you.</span>
        </legend>
        <AuthField label="Their full name" name="contact_name" value={value.contact_name} onChange={set("contact_name")} autoComplete="off" required minLength={2} maxLength={200} />
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <AuthSelect label="They are my" name="relationship" value={value.relationship} onChange={set("relationship")} required>
            <option value="" disabled />
            {RELATIONS.map((r) => <option key={r}>{r}</option>)}
          </AuthSelect>
          <AuthField label="Their phone number" name="contact_phone" value={value.contact_phone} onChange={set("contact_phone")} type="tel" inputMode="tel" autoComplete="off" required />
        </div>
      </fieldset>

      <label className="flex items-start gap-3 text-body-sm text-text-secondary cursor-pointer">
        <input type="checkbox" name="agrees" checked={value.agrees} onChange={(e) => onChange({ ...value, agrees: e.target.checked })} required className="mt-0.5 h-5 w-5 shrink-0 accent-[var(--color-primary)]" />
        <span>CareLine, an AI assistant, may call me and send me SMS. My clinic sees what I tell it about my health.</span>
      </label>
    </>
  );
}

/** Not at once: an SMS often needs a moment, and every code costs. */
function SendAgain({ busy, onSend }: { busy: boolean; onSend: () => void }) {
  const [left, setLeft] = useState(SEND_AGAIN_AFTER);
  useEffect(() => {
    const t = setInterval(() => setLeft((n) => Math.max(0, n - 1)), 1000);
    return () => clearInterval(t);
  }, []);
  return left ? (
    <span className="text-body-sm text-text-secondary tabular-nums">New code in {left} s</span>
  ) : (
    <button type="button" disabled={busy} onClick={onSend} className="font-label text-label-md text-primary min-h-11">
      Send a new code
    </button>
  );
}
