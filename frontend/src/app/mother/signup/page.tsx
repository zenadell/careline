import { AuthSplit } from "@/components/auth/AuthSplit";
import { MotherLogin } from "@/components/auth/MotherLogin";
import { Icon } from "@/components/ui/Icon";

export const metadata = { title: "Create your account — CareLine Mother" };

export default function MotherSignUpPage() {
  return (
    <AuthSplit
      scene="mother"
      title="Welcome, mama"
      subtitle="Create your own CareLine account in one minute"
      alternatives={[{ href: "/family/login", label: "I am her husband or family", icon: <Icon name="group" size={20} /> }]}
    >
      <MotherLogin next="/mother" isNew />
    </AuthSplit>
  );
}
