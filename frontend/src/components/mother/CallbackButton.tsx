"use client";

import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { requestNurseCallback } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";

/** Asks the backend for a nurse to call the patient back. */
export function CallbackButton({ variant, clinicPhone }: { variant: "primary" | "soft"; clinicPhone?: string }) {
  const [state, setState] = useState<"idle" | "busy" | "done" | "error">("idle");
  const [message, setMessage] = useState("");
  const onClick = async () => {
    setState("busy");
    try {
      setMessage((await requestNurseCallback()).message);
      setState("done");
    } catch (e) {
      setMessage(`${errorMessage(e)}${clinicPhone ? ` Please call your clinic on ${clinicPhone}.` : ""}`);
      setState("error");
    }
  };

  return (
    <AnimatePresence mode="wait" initial={false}>
      {state === "error" ? (
        <motion.div key="error" role="alert" initial={{ opacity: 0, scale: 0.94 }} animate={{ opacity: 1, scale: 1 }} className="w-full min-h-14 px-gutter-md py-3 rounded-[24px] bg-peach-soft text-on-surface flex items-center gap-3 font-label text-label-lg">
          <i className="bi bi-telephone-outbound-fill text-2xl text-primary" aria-hidden="true" />
          {clinicPhone ? (
            <a href={`tel:${clinicPhone.replace(/\s/g, "")}`} className="hover:underline">
              {message}
            </a>
          ) : (
            <span>{message}</span>
          )}
        </motion.div>
      ) : state === "done" ? (
        <motion.div key="done" role="status" initial={{ opacity: 0, scale: 0.94 }} animate={{ opacity: 1, scale: 1 }} transition={{ type: "spring", stiffness: 320, damping: 24 }} className="w-full min-h-14 px-gutter-md py-3 rounded-[24px] bg-success-container text-on-success-container flex items-center gap-3 font-label text-label-lg">
          <motion.i initial={{ scale: 0, rotate: -45 }} animate={{ scale: 1, rotate: 0 }} transition={{ type: "spring", stiffness: 400, damping: 14, delay: 0.1 }} className="bi bi-check-circle-fill text-2xl text-success" aria-hidden="true" />
          <span>
            Request sent. A nurse will call your phone within 30 minutes.
            <span className="block text-body-md font-semibold">{message}</span>
          </span>
        </motion.div>
      ) : variant === "soft" ? (
        <motion.button key="soft" type="button" onClick={onClick} disabled={state === "busy"} exit={{ opacity: 0, scale: 0.96 }} whileHover={{ y: -3 }} whileTap={{ scale: 0.98 }} className="w-full min-h-16 px-gutter-md py-3.5 rounded-[24px] bg-rose-soft flex items-center justify-between text-left disabled:opacity-60">
          <span className="flex items-center gap-3">
            <span className="w-11 h-11 rounded-full bg-surface-card text-primary text-xl flex items-center justify-center">
              <i className="bi bi-telephone-forward-fill" aria-hidden="true" />
            </span>
            <span>
              <span className="block font-label text-label-lg text-dark-wine">{state === "busy" ? "Sending request…" : "Request a nurse callback"}</span>
              <span className="block text-body-sm text-on-soft-blush">A nurse will call your phone within 30 mins</span>
            </span>
          </span>
          <i className="bi bi-chevron-right text-primary" aria-hidden="true" />
        </motion.button>
      ) : (
        <motion.button key="primary" type="button" onClick={onClick} disabled={state === "busy"} exit={{ opacity: 0, scale: 0.96 }} whileHover={{ y: -3 }} whileTap={{ scale: 0.98 }} className="group w-full min-h-14 pl-gutter-md pr-2 py-2 rounded-full bg-primary text-on-primary flex items-center justify-between gap-2 font-label text-label-lg disabled:opacity-60 hover:bg-secondary-berry transition-colors">
          <span className="flex items-center gap-2">
            <i className="bi bi-telephone-forward-fill" aria-hidden="true" />
            {state === "busy" ? "Sending request…" : "Ask a nurse to call me"}
          </span>
          <span className="w-11 h-11 rounded-full bg-peach text-on-peach flex items-center justify-center transition-transform duration-surface-enter group-hover:translate-x-1">
            <i className="bi bi-arrow-right" aria-hidden="true" />
          </span>
        </motion.button>
      )}
    </AnimatePresence>
  );
}
