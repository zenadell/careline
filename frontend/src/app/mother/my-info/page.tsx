import { InviteFamily } from "@/components/mother/InviteFamily";
import { MyInfoForm } from "@/components/mother/MyInfoForm";
import { Content, MobileFrame, MobileHeader } from "@/components/mother/MobileFrame";
import { RingtoneChoice } from "@/components/mother/RingtoneChoice";
import { getMotherHome, getMotherProfile } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "About Me — CareLine Mother" };

export default async function MotherMyInfoPage() {
  const [{ profile, languages }, home] = await Promise.all([getMotherProfile(), getMotherHome()]);
  return (
    <MobileFrame>
      <MobileHeader title="About me" subtitle="How CareLine reaches you, and how this app looks." icon="person-heart" />
      <Content className="flex flex-col gap-gutter-md lg:gap-gutter-lg">
        <MyInfoForm profile={profile} languages={languages} />
        {home.contact && <InviteFamily firstName={home.contact.firstName} joined={home.contact.joined} me={home.firstName} />}
        <RingtoneChoice />
      </Content>
    </MobileFrame>
  );
}
