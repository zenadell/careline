import Link from "next/link";
import { AuthFrame } from "@/components/auth/AuthFrame";
import { FacilitySignup } from "@/components/auth/FacilitySignup";

export const metadata = { title: "Register your facility — CareLine" };

export default function RegisterPage() {
  return (
    <AuthFrame
      footer={
        <p>
          Already on CareLine?{" "}
          <Link href="/login" className="text-primary font-semibold hover:underline">
            Staff sign in
          </Link>
        </p>
      }
    >
      <FacilitySignup />
    </AuthFrame>
  );
}
