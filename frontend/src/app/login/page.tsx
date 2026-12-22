import Link from "next/link";
import { Suspense } from "react";
import { AuthFrame, AuthSkeleton } from "@/components/auth/AuthFrame";
import { StaffLogin } from "@/components/auth/StaffLogin";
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
    <AuthFrame
      footer={
        <>
          <p>
            New facility?{" "}
            <Link href="/register" className="text-primary font-semibold hover:underline">
              Register for CareLine
            </Link>
          </p>
          <p>
            A mother registered with a clinic?{" "}
            <Link href="/mother/login" className="text-primary font-semibold hover:underline">
              Sign in with your phone
            </Link>
          </p>
        </>
      }
    >
      <Suspense fallback={<AuthSkeleton />}>
        <LoginForm searchParams={searchParams} />
      </Suspense>
    </AuthFrame>
  );
}
