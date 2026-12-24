import { AuthSplit } from "@/components/auth/AuthSplit";
import { FamilyJoin } from "@/components/auth/FamilyJoin";

export const metadata = { title: "Join — CareLine Family", referrer: "no-referrer" as const };

export default function FamilyJoinPage() {
  return (
    <AuthSplit
      scene="mother"
      title="She chose you"
      subtitle="You are the one CareLine calls if she needs help"
      footer={<p>You need no code and no password. Keep the page open after this: it is what rings.</p>}
    >
      <FamilyJoin />
    </AuthSplit>
  );
}
