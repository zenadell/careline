import Link from "next/link";
import { Icon } from "@/components/ui/Icon";
import { LogoMark } from "@/components/ui/Logo";

export default function Home() {
  const portals = [
    { href: "/overview", icon: "local_hospital", title: "CareLine Hospital", body: "Dashboard for nurses, midwives and doctors: patients, follow-ups, calls and clinical alerts." },
    { href: "/mother", icon: "pregnant_woman", title: "CareLine Mother", body: "Calm, voice-first companion for pregnant women: appointments, call history and support." },
  ];
  return (
    <main className="min-h-screen flex flex-col items-center justify-center gap-gutter-xl px-gutter-lg py-section">
      <div className="flex flex-col items-center gap-3 text-center">
        <div className="w-14 h-14 rounded-md bg-primary text-on-primary flex items-center justify-center">
          <LogoMark size={32} />
        </div>
        <h1 className="font-headline text-display-lg-mobile sm:text-display-lg text-primary">CareLine</h1>
        <p className="text-body-lg text-text-secondary max-w-md">AI-powered voice follow-up and early-warning platform for maternal healthcare.</p>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md w-full max-w-2xl">
        {portals.map((p) => (
          <Link key={p.href} href={p.href} className="bg-surface-card border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-2 hover:border-primary hover:bg-soft-blush/30 transition-colors duration-state-change">
            <Icon name={p.icon} size={28} className="text-primary" />
            <h2 className="font-headline text-headline-md text-on-surface">{p.title}</h2>
            <p className="text-body-sm text-text-secondary">{p.body}</p>
            <span className="font-label text-label-md text-primary mt-1">Open portal →</span>
          </Link>
        ))}
      </div>
    </main>
  );
}
