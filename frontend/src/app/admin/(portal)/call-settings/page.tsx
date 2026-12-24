import { CallSettingsView } from "@/components/admin/CallSettingsView";
import { FacilityCalls } from "@/components/admin/FacilityCalls";
import { FacilityVoice } from "@/components/admin/FacilityVoice";
import { CardHeader } from "@/components/dashboard/widgets";
import { PageHeader } from "@/components/ui/PageHeader";
import { getCallSettings, listFacilities } from "@/lib/api/admin";

export const instant = false;
export const metadata = { title: "Call settings — CareLine Admin" };

export default async function CallSettingsPage() {
  const [settings, all] = await Promise.all([getCallSettings(), listFacilities()]);
  const facilities = all.filter((f) => f.status !== "rejected");
  return (
    <>
      <PageHeader title="Call settings" description="How CareLine calls mothers. Every change is saved at once and used from the next call on." />
      <CallSettingsView settings={settings} />
      <section className="cl-card overflow-hidden cl-fade-up">
        <div className="px-5 pt-5 pb-3">
          <CardHeader title="Each facility" subtitle="Its own voice, call time and languages. The facility can change these too, in its own settings." />
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse min-w-[760px]">
            <thead>
              <tr className="border-b border-outline-variant/70">
                {["Facility", "Voice", "Call time and languages"].map((h) => (
                  <th key={h} scope="col" className="px-2.5 first:pl-5 last:pr-5 py-3 font-label text-label-sm uppercase tracking-wide text-text-secondary">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-outline-variant/60">
              {facilities.map((f) => (
                <tr key={f.id}>
                  <td className="px-2.5 first:pl-5 last:pr-5 py-3.5">
                    <span className="block font-label text-label-lg text-on-surface">{f.name}</span>
                    {f.status !== "approved" && <span className="block text-body-sm text-text-secondary">Not calling yet: {f.status}</span>}
                  </td>
                  <td className="px-2.5 first:pl-5 last:pr-5 py-3.5">
                    <FacilityVoice key={f.voice} id={f.id} name={f.name} voice={f.voice} />
                  </td>
                  <td className="px-2.5 first:pl-5 last:pr-5 py-3.5">
                    <FacilityCalls key={`${f.checkin_time} ${f.languages}`} id={f.id} name={f.name} time={f.checkin_time} languages={f.languages} />
                  </td>
                </tr>
              ))}
              {facilities.length === 0 && (
                <tr>
                  <td colSpan={3} className="px-5 py-10 text-center text-body-md text-text-secondary">
                    No facilities yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
