import Link from "next/link";
import { AuthSplit } from "@/components/auth/AuthSplit";
import { FacilitySignup } from "@/components/auth/FacilitySignup";

export const metadata = { title: "Register your facility — CareLine" };

export default function RegisterPage() {
  return (
    <AuthSplit
      scene="register"
      wide
      title="Register your facility"
      subtitle="A CareLine admin reviews every request before it goes live"
      footer={
        <p>
          Already on CareLine?{" "}
          <Link href="/login" className="font-semibold text-primary underline-offset-4 hover:underline">
            Login
          </Link>
        </p>
      }
    >
      <FacilitySignup />
    </AuthSplit>
  );
}
