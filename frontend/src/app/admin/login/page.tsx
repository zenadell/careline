import Link from "next/link";
import { Suspense } from "react";
import { FormSkeleton } from "@/components/auth/AuthField";
import { AuthSplit } from "@/components/auth/AuthSplit";
import { StaffLogin } from "@/components/auth/StaffLogin";
import { Icon } from "@/components/ui/Icon";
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
    <AuthSplit
      scene="admin"
      badge="Admin"
      title="Welcome back"
      subtitle="Platform admins always use 2-step sign-in"
      alternatives={[
        { href: "/login", label: "Hospital staff", icon: <Icon name="local_hospital" size={20} /> },
        { href: "/mother/login", label: "Mother", icon: <i className="bi bi-heart-pulse-fill" aria-hidden="true" /> },
      ]}
      footer={
        <p>
          Not an admin?{" "}
          <Link href="/" className="font-semibold text-primary underline-offset-4 hover:underline">
            Choose your portal
          </Link>
        </p>
      }
    >
      <Suspense fallback={<FormSkeleton />}>
        <LoginForm searchParams={searchParams} />
      </Suspense>
    </AuthSplit>
  );
}
