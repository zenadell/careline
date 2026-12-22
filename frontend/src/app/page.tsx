import Link from "next/link";
import { ThemeSwitch } from "@/components/theme/ThemeSwitch";
import { Icon } from "@/components/ui/Icon";
import { LogoMark } from "@/components/ui/Logo";

export default function Home() {
  const portals = [
    { href: "/overview", icon: "local_hospital", title: "Hospital", body: "For nurses, midwives and doctors: patients, follow-ups, calls and clinical alerts.", hero: true },
    { href: "/mother", icon: "pregnant_woman", title: "Mother", body: "A calm, voice-first companion: appointments, call history and support." },
    { href: "/admin", icon: "shield_person", title: "Platform admin", body: "Approve facilities, manage accounts, watch service health and the audit log." },
  ];
  return (
    <main className="relative min-h-screen overflow-hidden bg-canvas flex flex-col items-center justify-center gap-10 px-5 py-section">
      <div aria-hidden className="pointer-events-none absolute -top-48 left-1/2 -translate-x-1/2 w-[52rem] h-[52rem] rounded-full bg-[radial-gradient(circle,rgba(143,29,61,0.16),transparent_62%)] cl-breathe" />
      <div className="absolute top-4 right-4">
        <ThemeSwitch />
      </div>
      <div className="relative flex flex-col items-center gap-3 text-center cl-fade-up">
        <div className="w-16 h-16 rounded-[22px] cl-card-hero flex items-center justify-center shadow-[0_18px_36px_-16px_var(--color-glow)]">
          <LogoMark size={34} />
        </div>
        <h1 className="font-headline text-display-lg-mobile sm:text-display-lg text-primary">CareLine</h1>
        <p className="text-body-lg text-text-secondary max-w-md">Voice follow-up and early warning for every mother, between every clinic visit.</p>
      </div>
      <div className="relative grid grid-cols-1 md:grid-cols-3 gap-5 w-full max-w-4xl">
        {portals.map((p, i) => (
          <Link
            key={p.href}
            href={p.href}
            style={{ animationDelay: `${120 + i * 70}ms` }}
            className={`group cl-card ${p.hero ? "cl-card-hero" : ""} p-6 flex flex-col gap-3 cl-fade-up transition-transform duration-300 hover:-translate-y-1`}
          >
            <span className={`cl-icon-tile ${p.hero ? "!border-white/25 bg-white/10 text-white" : "text-primary bg-soft-blush/60"}`}>
              <Icon name={p.icon} size={24} />
            </span>
            <h2 className="font-headline text-[19px] leading-6">{p.title}</h2>
            <p className={`text-body-sm flex-1 ${p.hero ? "text-white/80" : "text-text-secondary"}`}>{p.body}</p>
            <span className={`inline-flex items-center gap-1 font-label text-label-md ${p.hero ? "text-white" : "text-primary"}`}>
              Open
              <Icon name="arrow_forward" size={16} className="transition-transform group-hover:translate-x-1" />
            </span>
          </Link>
        ))}
      </div>
      <p className="relative text-body-sm text-text-secondary">
        Running a clinic or hospital?{" "}
        <Link href="/register" className="text-primary font-semibold hover:underline">
          Register your facility
        </Link>
      </p>
    </main>
  );
}
