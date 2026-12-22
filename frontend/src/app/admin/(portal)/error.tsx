"use client";

import Link from "next/link";
import { Icon } from "@/components/ui/Icon";
import { button } from "@/components/ui/button";

/** Shown inside the hospital shell when a page could not load its data. */
export default function AdminError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  const denied = /role cannot|permission/i.test(error.message);
  return (
    <div role="alert" className="cl-card p-gutter-xl flex flex-col items-center gap-gutter-md text-center">
      <Icon name={denied ? "lock" : "cloud_off"} size={36} className="text-primary" />
      <h1 className="font-headline text-headline-md text-on-surface">{denied ? "Your role can't open this page" : "This page couldn't load"}</h1>
      <p className="text-body-md text-text-secondary max-w-md">
        {denied ? "This needs a platform admin account." : "CareLine couldn't reach the server. Check your connection and try again."}
      </p>
      <div className="flex gap-gutter-sm">
        {!denied && (
          <button type="button" onClick={reset} className={button.primary}>
            Try again
          </button>
        )}
        <Link href="/admin" className={button.secondary}>
          Go to overview
        </Link>
      </div>
    </div>
  );
}
