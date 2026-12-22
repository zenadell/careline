"use client";

import { AnimatePresence, motion } from "motion/react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { HoverCard } from "@/components/motion/Motion";
import { ThemeSwitch } from "@/components/theme/ThemeSwitch";
import { logout, saveMotherProfile } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";
import type { MotherProfile } from "@/lib/types";
import { IconBadge } from "./MobileFrame";

const input =
  "w-full min-h-[52px] rounded-[18px] border border-outline-variant bg-cream px-gutter-md py-2.5 text-body-lg text-on-surface focus:border-primary focus:ring-2 focus:ring-primary/20 focus:outline-none transition-colors";
const card = "bg-surface-card rounded-[28px] p-gutter-md lg:p-gutter-lg flex flex-col gap-gutter-md cl-soft-shadow border border-outline-variant/60";

function Field({ icon, label, children }: { icon: string; label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="font-label text-label-lg text-on-surface flex items-center gap-2">
        <i className={`bi bi-${icon} text-primary`} aria-hidden="true" /> {label}
      </span>
      {children}
    </label>
  );
}

export function MyInfoForm({
  profile,
  languages,
  editable,
  clinicPhone,
}: {
  profile: MotherProfile;
  languages: string[];
  /** False until the backend has a profile endpoint: details are then shown read-only. */
  editable: boolean;
  clinicPhone: string;
}) {
  const router = useRouter();
  const [p, setP] = useState(profile);
  const [state, setState] = useState<"idle" | "busy" | "saved">("idle");
  const [error, setError] = useState<string | null>(null);
  const [leaving, setLeaving] = useState(false);
  const signOut = async () => {
    setLeaving(true);
    try {
      await logout();
    } catch {
      /* already signed out */
    }
    router.replace("/mother/login");
    router.refresh();
  };
  const set = (k: keyof MotherProfile) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    setP({ ...p, [k]: e.target.value });
    setState("idle");
  };

  return (
    <form
      className="grid grid-cols-1 lg:grid-cols-2 gap-gutter-md lg:gap-gutter-lg items-start"
      onSubmit={async (e) => {
        e.preventDefault();
        if (!editable) return;
        setState("busy");
        setError(null);
        try {
          await saveMotherProfile();
          setState("saved");
        } catch (err) {
          setError(errorMessage(err));
          setState("idle");
        }
      }}
    >
      <HoverCard as="section" className={card}>
        <div className="flex items-center gap-3">
          <span className="w-14 h-14 rounded-full bg-peach text-on-peach flex items-center justify-center font-headline text-headline-md">{p.name.slice(0, 1).toUpperCase() || <i className="bi bi-person-heart" aria-hidden="true" />}</span>
          <div>
            <h2 className="font-headline text-headline-md text-dark-wine">{p.name}</h2>
            <p className="text-body-sm text-text-secondary">How CareLine reaches you</p>
          </div>
        </div>
        {editable ? (
          <>
        <Field icon="telephone-fill" label="Phone number for calls">
          <input type="tel" value={p.phone} onChange={set("phone")} required className={`${input} font-mono`} />
        </Field>
        <Field icon="translate" label="Language for calls">
          <select value={p.language} onChange={set("language")} className={input}>
            {languages.map((l) => (
              <option key={l}>{l}</option>
            ))}
          </select>
        </Field>
        <Field icon="house-heart-fill" label="Home address">
          <input value={p.address} onChange={set("address")} className={`${input} text-body-md`} />
        </Field>
          </>
        ) : (
          <p className="p-gutter-md rounded-[20px] bg-peach-soft text-body-md text-on-surface">
            To change your phone number, call language, address or emergency contact, please call your clinic on{" "}
            <a href={`tel:${clinicPhone.replace(/\s/g, "")}`} className="font-mono font-semibold text-primary hover:underline">
              {clinicPhone}
            </a>
            . A nurse will update it for you.
          </p>
        )}
      </HoverCard>

      <div className="flex flex-col gap-gutter-md">
        {editable && (
        <HoverCard as="section" delay={0.08} className={card}>
          <fieldset className="flex flex-col gap-gutter-md">
            <legend className="sr-only">Emergency contact</legend>
            <div className="flex items-center gap-3">
              <IconBadge icon="people-fill" />
              <div>
                <h2 className="font-headline text-headline-sm text-dark-wine">Emergency contact</h2>
                <p className="text-body-sm text-text-secondary">Someone we can reach if we can&apos;t reach you</p>
              </div>
            </div>
            <Field icon="person-fill" label="Name & relationship">
              <input value={p.emergencyName} onChange={set("emergencyName")} className={`${input} text-body-md`} />
            </Field>
            <Field icon="telephone-fill" label="Phone number">
              <input type="tel" value={p.emergencyPhone} onChange={set("emergencyPhone")} className={`${input} text-body-md font-mono`} />
            </Field>
          </fieldset>
        </HoverCard>
        )}

        <HoverCard as="section" delay={0.14} className={`${card} !flex-row flex-wrap items-center justify-between`}>
          <div className="flex items-center gap-3">
            <IconBadge icon="palette-fill" tone="lilac" />
            <div>
              <h2 className="font-headline text-headline-sm text-dark-wine">Appearance</h2>
              <p className="text-body-sm text-text-secondary">Light, dark, or match my phone</p>
            </div>
          </div>
          <ThemeSwitch />
        </HoverCard>

        {editable && (
        <motion.button whileHover={{ y: -3 }} whileTap={{ scale: 0.98 }} type="submit" disabled={state === "busy"} className="w-full min-h-14 rounded-full bg-primary text-on-primary font-label text-label-lg hover:bg-secondary-berry transition-colors disabled:opacity-60">
          {state === "busy" ? "Saving…" : "Save my information"}
        </motion.button>
        )}
        {error && (
          <p role="alert" className="px-gutter-md py-3 rounded-[20px] bg-critical-container text-body-md text-on-critical-container">
            {error}
          </p>
        )}
        <AnimatePresence>
          {state === "saved" && (
            <motion.p role="status" initial={{ opacity: 0, y: 10, scale: 0.96 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0 }} className="flex items-center gap-2 px-gutter-md py-3 rounded-[20px] bg-success-container text-body-md text-on-success-container">
              <motion.i initial={{ scale: 0, rotate: -45 }} animate={{ scale: 1, rotate: 0 }} transition={{ type: "spring", stiffness: 400, damping: 14 }} className="bi bi-check-circle-fill text-xl text-success" aria-hidden="true" />
              Your information has been saved.
            </motion.p>
          )}
        </AnimatePresence>

        <motion.button
          whileHover={{ y: -3 }}
          whileTap={{ scale: 0.98 }}
          type="button"
          onClick={signOut}
          disabled={leaving}
          className="w-full min-h-14 rounded-full bg-surface-card text-primary border border-outline-variant/60 cl-soft-shadow flex items-center justify-center gap-2 font-label text-label-lg disabled:opacity-60"
        >
          <i className="bi bi-box-arrow-right" aria-hidden="true" />
          {leaving ? "Signing out…" : "Sign out"}
        </motion.button>
      </div>
    </form>
  );
}
