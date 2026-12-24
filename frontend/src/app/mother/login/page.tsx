import { Suspense } from "react";
import { FormSkeleton } from "@/components/auth/AuthField";
import { AuthSplit } from "@/components/auth/AuthSplit";
import { MotherLogin } from "@/components/auth/MotherLogin";
import { Icon } from "@/components/ui/Icon";
import { safeNext } from "@/lib/safeNext";

export const metadata = { title: "Sign in — CareLine Mother" };

async function Form({ searchParams }: { searchParams: PageProps<"/mother/login">["searchParams"] }) {
  const sp = await searchParams;
  const reason = typeof sp.reason === "string" && !/not signed in/i.test(sp.reason) ? sp.reason.slice(0, 200) : undefined;
  return <MotherLogin next={safeNext(sp.next, "/mother")} reason={reason} />;
}

export default function MotherLoginPage({ searchParams }: PageProps<"/mother/login">) {
  return (
    <AuthSplit
      scene="mother"
      title="Welcome, mama"
      subtitle="Sign in with the phone number your clinic registered"
      alternatives={[{ href: "/family/login", label: "I am her husband or family", icon: <Icon name="group" size={20} /> }, { href: "/login", label: "I work at a clinic", icon: <Icon name="local_hospital" size={20} /> }]}
      footer={<p>You don&apos;t need this app to get CareLine calls. They come to your normal phone.</p>}
    >
      <Suspense fallback={<FormSkeleton rows={1} />}>
        <Form searchParams={searchParams} />
      </Suspense>
    </AuthSplit>
  );
}
