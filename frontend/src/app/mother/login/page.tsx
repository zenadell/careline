import Link from "next/link";
import { Suspense } from "react";
import { MotherLogin } from "@/components/auth/MotherLogin";
import { BabyOrb } from "@/components/mother/BabyOrb";
import { ThemeSwitch } from "@/components/theme/ThemeSwitch";
import { safeNext } from "@/lib/safeNext";

export const metadata = { title: "Sign in — CareLine Mother" };

async function Form({ searchParams }: { searchParams: PageProps<"/mother/login">["searchParams"] }) {
  const sp = await searchParams;
  const reason = typeof sp.reason === "string" && !/not signed in/i.test(sp.reason) ? sp.reason.slice(0, 200) : undefined;
  return <MotherLogin next={safeNext(sp.next, "/mother")} reason={reason} />;
}

export default function MotherLoginPage({ searchParams }: PageProps<"/mother/login">) {
  return (
    <div className="relative min-h-screen bg-cream overflow-x-clip flex flex-col">
      <div aria-hidden="true" className="pointer-events-none absolute -top-32 -right-24 w-[28rem] h-[28rem] rounded-full bg-rose/30 blur-3xl cl-breathe" />
      <div aria-hidden="true" className="pointer-events-none absolute bottom-0 -left-32 w-[26rem] h-[26rem] rounded-full bg-peach/25 blur-3xl cl-breathe" style={{ animationDelay: "2s" }} />
      <div className="relative flex justify-end p-gutter-md">
        <ThemeSwitch />
      </div>
      <main className="relative flex-1 w-full max-w-5xl mx-auto px-gutter-md pb-section grid grid-cols-1 lg:grid-cols-2 gap-gutter-lg items-center">
        <div className="flex flex-col items-center lg:items-start gap-gutter-md text-center lg:text-left">
          <div className="lg:hidden">
            <BabyOrb size="sm" bubbles={false} />
          </div>
          <div className="hidden lg:block">
            <BabyOrb size="lg" />
          </div>
          <h1 className="font-headline text-headline-lg lg:text-display-lg text-dark-wine">Welcome to CareLine</h1>
          <p className="text-body-lg text-text-secondary max-w-md">See your baby&apos;s journey, your next clinic visit and every CareLine call — all in one calm place.</p>
        </div>
        <div className="flex flex-col items-center gap-gutter-md">
          <Suspense fallback={<div className="w-full max-w-md h-64 rounded-[32px] bg-surface-card animate-pulse" />}>
            <Form searchParams={searchParams} />
          </Suspense>
          <p className="text-body-sm text-text-secondary text-center max-w-md">
            You don&apos;t need this app to get CareLine calls — they come to your normal phone. Hospital staff?{" "}
            <Link href="/login" className="text-primary font-semibold hover:underline">
              Sign in here
            </Link>
          </p>
        </div>
      </main>
    </div>
  );
}
