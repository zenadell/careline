import { MyInfoForm } from "@/components/mother/MyInfoForm";
import { Content, MobileFrame, MobileHeader } from "@/components/mother/MobileFrame";
import { getMotherProfile, getMotherSupport } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "About Me — CareLine Mother" };

export default async function MotherMyInfoPage() {
  const [{ profile, languages, editable }, support] = await Promise.all([getMotherProfile(), getMotherSupport()]);
  return (
    <MobileFrame>
      <MobileHeader title="About me" subtitle="How CareLine reaches you, and how this app looks." icon="person-heart" />
      <Content>
        <MyInfoForm profile={profile} languages={languages} editable={editable} clinicPhone={support.facilityPhone} />
      </Content>
    </MobileFrame>
  );
}
