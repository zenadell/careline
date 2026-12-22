import Link from "next/link";
import { Suspense } from "react";
import { StaffLogin } from "@/components/auth/StaffLogin";
import { ThemeSwitch } from "@/components/theme/ThemeSwitch";
import { LogoMark } from "@/components/ui/Logo";
import { safeNext } from "@/lib/safeNext";

export const metadata = { title: "Sign in — CareLine Hospital" };

async function LoginForm({ searchParams }: { searchParams: PageProps<"/login">["searchParams"] }) {
  const sp = await searchParams;
  const str = (k: string) => (typeof sp[k] === "string" ? (sp[k] as string) : undefined);
  return (
    <StaffLogin
      next={safeNext(str("next"), "/overview")}
      reason={str("reason")?.slice(0, 200)}
      facilityId={str("facility")}
      initialStep={str("step") === "password" ? "password" : undefined}
    />
  );
}

export default function LoginPage({ searchParams }: PageProps<"/login">) {
  return (
    <main className="min-h-screen flex flex-col items-center justify-center gap-gutter-lg px-gutter-lg py-section">
      <div className="absolute top-gutter-md right-gutter-md">
        <ThemeSwitch />
      </div>
      <Link href="/" className="flex items-center gap-3">
        <span className="w-11 h-11 rounded-md bg-primary text-on-primary flex items-center justify-center">
          <LogoMark size={26} />
        </span>
        <span className="font-headline text-headline-lg text-primary">CareLine</span>
      </Link>
      <Suspense fallback={<div className="w-full max-w-sm h-80 rounded-md bg-surface-card border border-outline-variant animate-pulse" />}>
        <LoginForm searchParams={searchParams} />
      </Suspense>
      <p className="text-body-sm text-text-secondary text-center max-w-sm">
        Are you a mother registered with a clinic?{" "}
        <Link href="/mother/login" className="text-primary font-semibold hover:underline">
          Sign in with your phone
        </Link>
      </p>
    </main>
  );
}
