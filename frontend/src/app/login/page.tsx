import Link from "next/link";
import { Suspense } from "react";
import { FormSkeleton } from "@/components/auth/AuthField";
import { AuthSplit } from "@/components/auth/AuthSplit";
import { StaffLogin } from "@/components/auth/StaffLogin";
import { Icon } from "@/components/ui/Icon";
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
    <AuthSplit
      scene="staff"
      title="Welcome back"
      subtitle="Sign in to your facility's CareLine"
      alternatives={[
        { href: "/mother/login", label: "Mother", icon: <i className="bi bi-heart-pulse-fill" aria-hidden="true" /> },
        { href: "/admin/login", label: "Platform admin", icon: <Icon name="shield_person" size={20} /> },
      ]}
      footer={
        <p>
          New facility?{" "}
          <Link href="/register" className="font-semibold text-primary underline-offset-4 hover:underline">
            Register for CareLine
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
