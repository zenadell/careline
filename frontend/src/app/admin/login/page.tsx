import Link from "next/link";
import { Suspense } from "react";
import { AuthFrame, AuthSkeleton } from "@/components/auth/AuthFrame";
import { StaffLogin } from "@/components/auth/StaffLogin";
import { safeNext } from "@/lib/safeNext";

export const metadata = { title: "Sign in — CareLine Admin" };

async function LoginForm({ searchParams }: { searchParams: PageProps<"/admin/login">["searchParams"] }) {
  const sp = await searchParams;
  const str = (k: string) => (typeof sp[k] === "string" ? (sp[k] as string) : undefined);
  const next = safeNext(str("next"), "/admin");
  return (
    <StaffLogin
      portal="admin"
      next={next.startsWith("/admin") ? next : "/admin"}
      reason={str("reason")?.slice(0, 200)}
      initialStep={str("step") === "password" ? "password" : undefined}
    />
  );
}

export default function AdminLoginPage({ searchParams }: PageProps<"/admin/login">) {
  return (
    <AuthFrame
      badge="Admin"
      footer={
        <p>
          Working at a facility?{" "}
          <Link href="/login" className="text-primary font-semibold hover:underline">
            Staff sign in
          </Link>
        </p>
      }
    >
      <Suspense fallback={<AuthSkeleton />}>
        <LoginForm searchParams={searchParams} />
      </Suspense>
    </AuthFrame>
  );
}
