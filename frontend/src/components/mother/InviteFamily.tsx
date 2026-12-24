"use client";

import { useState } from "react";
import { inviteFamily } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";
import { SoftCard } from "./MobileFrame";

const button = "inline-flex items-center justify-center gap-2 min-h-12 px-gutter-md rounded-full font-label text-label-lg transition-colors";

/**
 * She sends the person CareLine rings for her a link, from her own phone and in her own name. It signs them in without any code. The
 * buttons that open another app are plain links, made before she presses them: phones block an app that opens after waiting.
 */
export function InviteFamily({ firstName, joined, me }: { firstName: string; joined: boolean; me: string }) {
  const [link, setLink] = useState<{ url: string; phone: string } | null>(null);
  const [state, setState] = useState<"idle" | "busy" | "copied">("idle");
  const [error, setError] = useState<string | null>(null);

  const make = async () => {
    setState("busy");
    setError(null);
    try {
      const { token, phone } = await inviteFamily();
      setLink({ url: `${window.location.origin}/family/join#${token}`, phone }); // after the #, so no server writes it down
    } catch (e) {
      setError(errorMessage(e));
    }
    setState("idle");
  };

  const text = link && `Hello ${firstName}, it is ${me}. If I need help in my pregnancy, CareLine will call you. Open this on your phone so it can ring you: ${link.url}`;
  return (
    <SoftCard delay={0.12} className="flex flex-col gap-gutter-md">
      <div>
        <h2 className="font-headline text-headline-md text-dark-wine">{joined ? `${firstName} is connected` : `Invite ${firstName}`}</h2>
        <p className="text-body-md text-text-secondary">
          {joined
            ? `CareLine can ring ${firstName} if you need help. Does ${firstName} have a new phone? Send a new link.`
            : `CareLine rings ${firstName} if you need help. Send ${firstName} your link first. No code is needed.`}
        </p>
      </div>
      {error && <p role="alert" className="p-3 rounded-2xl text-body-md bg-critical-container text-on-critical-container">{error}</p>}
      {!link || !text ? (
        <button type="button" onClick={make} disabled={state === "busy"} className={`${button} self-start ${joined ? "border border-outline-variant text-primary" : "bg-primary text-on-primary hover:bg-secondary-berry"} disabled:opacity-60`}>
          <i className="bi bi-link-45deg text-xl" aria-hidden="true" /> {state === "busy" ? "One moment…" : joined ? "Make a new link" : `Send ${firstName} my link`}
        </button>
      ) : (
        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap gap-2">
            <a href={`https://wa.me/${link.phone.replace(/\D/g, "")}?text=${encodeURIComponent(text)}`} target="_blank" rel="noopener noreferrer" className={`${button} bg-primary text-on-primary hover:bg-secondary-berry`}>
              <i className="bi bi-whatsapp" aria-hidden="true" /> WhatsApp
            </a>
            <a href={`sms:${link.phone}?&body=${encodeURIComponent(text)}`} className={`${button} border border-outline-variant text-primary`}>
              <i className="bi bi-chat-dots-fill" aria-hidden="true" /> SMS from my phone
            </a>
            <button
              type="button"
              className={`${button} border border-outline-variant text-primary`}
              onClick={() => navigator.clipboard.writeText(text).then(() => setState("copied"), () => setError("Your phone did not let us copy it. Please use WhatsApp or SMS."))}
            >
              <i className={`bi bi-${state === "copied" ? "check-lg" : "copy"}`} aria-hidden="true" /> {state === "copied" ? "Copied" : "Copy"}
            </button>
          </div>
          <p className="text-body-sm text-text-secondary">The link works once, for three days. Send it only to {firstName}.</p>
        </div>
      )}
    </SoftCard>
  );
}
