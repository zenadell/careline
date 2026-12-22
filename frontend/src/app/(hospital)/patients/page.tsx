import { PatientDirectory } from "@/components/hospital/PatientDirectory";
import { getCurrentUser, listAssignableStaff, listPatients } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "Patient Directory — CareLine" };

export default async function PatientsPage({ searchParams }: PageProps<"/patients">) {
  const sp = await searchParams;
  const q = typeof sp.q === "string" ? sp.q : "";
  const register = sp.register === "1";
  const [patients, me, staff] = await Promise.all([listPatients(), getCurrentUser(), listAssignableStaff()]);
  return <PatientDirectory patients={patients} canRegister={me.permissions.includes("patients:write")} initialQuery={q} initialRegisterOpen={register} staff={staff} />;
}
