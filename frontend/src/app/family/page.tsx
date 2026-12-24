import { FamilyPhone } from "@/components/mother/FamilyPhone";
import { getFamily } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "CareLine Family" };

export default async function FamilyPage() {
  const f = await getFamily();
  return <FamilyPhone name={f.name} people={f.for.map((p) => ({ name: p.first_name, relationship: p.relationship, clinic: p.clinic }))} />;
}
