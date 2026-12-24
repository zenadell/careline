import Link from "next/link";
import { Suspense } from "react";
import { FormSkeleton } from "@/components/auth/AuthField";
import { AuthSplit } from "@/components/auth/AuthSplit";
import { MotherLogin } from "@/components/auth/MotherLogin";
import { Icon } from "@/components/ui/Icon";

export const metadata = { title: "Sign in — CareLine Family" };

async function Form({ searchParams }: { searchParams: PageProps<"/family/login">["searchParams"] }) {
  const sp = await searchParams;
  const reason = typeof sp.reason === "string" && !/not signed in/i.test(sp.reason) ? sp.reason.slice(0, 200) : undefined;
  return <MotherLogin next="/family" reason={reason} portal="family" />;
}

export default function FamilyLoginPage({ searchParams }: PageProps<"/family/login">) {
  return (
    <AuthSplit
      scene="mother"
      title="You are the one we call"
      subtitle="Sign in with the number she gave as her emergency contact"
      alternatives={[{ href: "/mother/login", label: "I am the mother", icon: <Icon name="pregnant_woman" size={20} /> }]}
      footer={
        <p>
          No SMS? Ask her to send you her link: it is on her CareLine page and needs no code.{" "}
          <Link href="/family/join" className="font-semibold text-primary underline-offset-4 hover:underline">I have her link</Link>
        </p>
      }
    >
      <Suspense fallback={<FormSkeleton rows={1} />}>
        <Form searchParams={searchParams} />
      </Suspense>
    </AuthSplit>
  );
}
