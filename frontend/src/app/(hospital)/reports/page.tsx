import { ReportsView } from "@/components/hospital/ReportsView";
import { getAllReports } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "Reports & Analytics — CareLine" };

export default async function ReportsPage() {
  return <ReportsView reports={await getAllReports()} />;
}
