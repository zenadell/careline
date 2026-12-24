"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { Dialog } from "@/components/ui/Dialog";
import { PageHeader } from "@/components/ui/PageHeader";
import { Pill } from "@/components/ui/Pill";
import { button, field } from "@/components/ui/button";
import { useToast } from "@/components/ui/useToast";
import { registerPatient } from "@/lib/api/actions";
import { ApiError, errorMessage } from "@/lib/api/errors";
import { LANGUAGES, todayLagos } from "@/lib/api/map";
import type { NewPatientInput, Patient } from "@/lib/types";

const PAGE_SIZE = 10;
const STATUS_FILTERS = ["All Statuses", "Active • Antenatal", "Active • Post-discharge", "Escalated / Alert", "Paused"] as const;
const SORTS = [
  { value: "followup", label: "Sort: Next Follow-up (Soonest)" },
  { value: "name", label: "Sort: Name (A–Z)" },
];

function matchesStatus(p: Patient, filter: string) {
  if (filter === "All Statuses") return true;
  if (filter === "Escalated / Alert") return !!p.openAlert;
  return p.status.label === filter;
}

export function PatientDirectory({
  patients,
  canRegister,
  initialQuery,
  initialRegisterOpen,
  staff,
}: {
  patients: Patient[];
  canRegister: boolean;
  initialQuery: string;
  initialRegisterOpen: boolean;
  staff: { id: string; name: string }[];
}) {
  const [query, setQuery] = useState(initialQuery);
  const [status, setStatus] = useState<string>("All Statuses");
  const [sort, setSort] = useState("followup");
  const [page, setPage] = useState(1);
  const [registerOpen, setRegisterOpen] = useState(initialRegisterOpen && canRegister);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = patients.filter((p) => {
      const text = `${p.name} ${p.ref}`.toLowerCase();
      return (!q || text.includes(q)) && matchesStatus(p, status);
    });
    return [...list].sort((a, b) => sort === "name"
        ? a.name.localeCompare(b.name)
        : Number(b.noPregnancy ?? 0) - Number(a.noPregnancy ?? 0) || a.nextFollowUpAt.localeCompare(b.nextFollowUpAt), // new mothers first: they have no calls planned yet
    );
  }, [patients, query, status, sort]);

  const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const current = Math.min(page, pages);
  const rows = filtered.slice((current - 1) * PAGE_SIZE, current * PAGE_SIZE);
  const from = filtered.length ? (current - 1) * PAGE_SIZE + 1 : 0;
  const to = Math.min(current * PAGE_SIZE, filtered.length);

  const reset = <T,>(fn: (v: T) => void) => (v: T) => {
    fn(v);
    setPage(1);
  };

  return (
    <>
      <PageHeader
        title="Patient Directory"
        description={`${patients.length} registered patients across antenatal & postnatal care`}
        actions={
          canRegister && (
            <button type="button" onClick={() => setRegisterOpen(true)} className={button.primary}>
              <Icon name="add" size={18} />
              Add Patient
            </button>
          )
        }
      />

      <section aria-label="Search and filters" className="cl-card p-gutter-md flex flex-wrap items-center gap-gutter-md">
        <div className="relative flex-1 min-w-[220px]">
          <Icon name="search" size={18} className="text-text-secondary absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="search"
            value={query}
            onChange={(e) => reset(setQuery)(e.target.value)}
            aria-label="Filter patients"
            placeholder="Filter by patient name or hospital number..."
            className={`${field} pl-9`}
          />
        </div>
        <select aria-label="Filter by monitoring status" value={status} onChange={(e) => reset(setStatus)(e.target.value)} className={`${field} w-auto`}>
          {STATUS_FILTERS.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
        <select aria-label="Sort patients" value={sort} onChange={(e) => setSort(e.target.value)} className={`${field} w-auto`}>
          {SORTS.map((s) => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </select>
      </section>

      <section className="cl-card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead className="bg-surface-subtle border-b border-outline-variant">
              <tr>
                {["Patient Name", "Hospital No.", "Phone Number", "Language", "Pregnancy", "Monitoring Status", "Next Follow-up"].map((h) => (
                  <th key={h} scope="col" className={`px-gutter-md py-3 font-label text-label-md ${h === "Next Follow-up" && sort === "followup" ? "text-primary" : "text-on-surface"}`}>
                    {h}
                  </th>
                ))}
                <th scope="col" className="px-gutter-md py-3 text-right font-label text-label-md text-on-surface">
                  Profile
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-outline-variant">
              {rows.map((p) => (
                <tr key={p.id} className="hover:bg-soft-blush/30 transition-colors duration-state-change">
                  <td className="px-gutter-md py-3.5">
                    <Link href={`/patients/${p.id}`} className="font-label text-label-lg text-primary hover:underline">
                      {p.name}
                    </Link>
                    {p.selfRegistered && <span className="block text-body-sm text-text-secondary">{p.noPregnancy ? "New: signed up herself, no due date yet" : "Signed up herself"}</span>}
                  </td>
                  <td className="px-gutter-md py-3.5 font-mono text-mono-md text-text-secondary tabular-nums">{p.ref}</td>
                  <td className="px-gutter-md py-3.5 font-mono text-mono-md text-on-surface tabular-nums whitespace-nowrap">{p.phone}</td>
                  <td className="px-gutter-md py-3.5 text-body-md text-on-surface">{p.language}</td>
                  <td className="px-gutter-md py-3.5 text-body-md text-on-surface whitespace-nowrap">
                    {p.pregnancy.gestationalAge !== "—" ? p.pregnancy.gestationalAge : "—"}
                    <span className="block text-body-sm text-text-secondary">EDD {p.pregnancy.edd}</span>
                  </td>
                  <td className="px-gutter-md py-3.5 whitespace-nowrap">
                    {p.openAlert ? <Pill tone="critical">Open alert</Pill> : <Pill tone={p.status.tone}>{p.status.label}</Pill>}
                  </td>
                  <td className="px-gutter-md py-3.5 text-body-md text-on-surface tabular-nums whitespace-nowrap">{p.nextFollowUp}</td>
                  <td className="px-gutter-md py-3.5 text-right">
                    <Link href={`/patients/${p.id}`} className="font-label text-label-md text-primary hover:underline">
                      Open
                    </Link>
                  </td>
                </tr>
              ))}
              {rows.length === 0 && (
                <tr>
                  <td colSpan={8} className="px-gutter-md py-section text-center">
                    <p className="font-label text-label-lg text-on-surface">{patients.length ? "No patients match your filters" : "No patients registered yet"}</p>
                    <p className="text-body-sm text-text-secondary">{patients.length ? "Try a different name or hospital number." : "Use “Add Patient” to register the first one."}</p>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <div className="px-gutter-md py-3 border-t border-outline-variant bg-surface flex flex-wrap items-center justify-between gap-gutter-sm">
          <span className="text-body-sm text-text-secondary tabular-nums">
            Showing {from}–{to} of {filtered.length} patients
          </span>
          <nav aria-label="Pagination" className="flex items-center gap-1">
            <button type="button" disabled={current === 1} onClick={() => setPage(current - 1)} className="px-3.5 py-1.5 rounded-full border border-outline-variant bg-surface-card text-on-surface hover:bg-soft-blush disabled:opacity-50 disabled:pointer-events-none text-label-md font-label">
              Previous
            </button>
            {Array.from({ length: pages }, (_, i) => i + 1).map((n) => (
              <button
                key={n}
                type="button"
                aria-current={n === current ? "page" : undefined}
                onClick={() => setPage(n)}
                className={`px-3 py-1.5 rounded-full text-label-md font-label tabular-nums ${n === current ? "bg-primary text-on-primary" : "border border-outline-variant bg-surface-card text-on-surface hover:bg-soft-blush"}`}
              >
                {n}
              </button>
            ))}
            <button type="button" disabled={current === pages} onClick={() => setPage(current + 1)} className="px-3.5 py-1.5 rounded-full border border-outline-variant bg-surface-card text-on-surface hover:bg-soft-blush disabled:opacity-50 disabled:pointer-events-none text-label-md font-label">
              Next
            </button>
          </nav>
        </div>
      </section>

      {canRegister && <RegisterDialog open={registerOpen} onClose={() => setRegisterOpen(false)} staff={staff} />}
    </>
  );
}

const label = "font-label text-label-md text-on-surface";
const check = "mt-0.5 rounded border-outline text-primary focus:ring-primary h-5 w-5 shrink-0";

/** POST /hospital/patients — fields follow PatientRegisterIn in backend/app/schemas.py. */
function RegisterDialog({ open, onClose, staff }: { open: boolean; onClose: () => void; staff: { id: string; name: string }[] }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const { toast, node } = useToast();
  const today = todayLagos();
  const fieldError = (name: string) => error?.fields.find((f) => f.field === name || f.field.startsWith(`${name}.`))?.message;

  return (
    <Dialog open={open} title="Register patient" onClose={onClose}>
      <form
        className="flex flex-col gap-gutter-md"
        onSubmit={async (e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          const s = (k: string) => String(f.get(k) ?? "").trim();
          const n = (k: string) => (s(k) === "" ? null : Number(s(k)));
          const lang = s("language") as NewPatientInput["language"];
          const input: NewPatientInput = {
            hospital_number: s("hospital_number"),
            full_name: s("full_name"),
            phone: s("phone"),
            date_of_birth: s("date_of_birth") || null,
            language: lang,
            address: s("address"),
            landmark: s("landmark"),
            lmp: s("lmp"),
            gravida: n("gravida"),
            parity: n("parity"),
            emergency_contact: s("ec_name") ? { name: s("ec_name"), relationship: s("ec_relationship"), phone: s("ec_phone"), language: lang } : null,
            consent: {
              data_processing: f.get("c_data") === "on",
              automated_calls: f.get("c_calls") === "on",
              sms: f.get("c_sms") === "on",
              call_recording: f.get("c_recording") === "on",
              method: s("c_method") === "written" ? "written" : "verbal",
            },
            auto_schedule_checkins: f.get("auto") === "on",
            assigned_to: s("assigned_to") || null,
          };
          setBusy(true);
          setError(null);
          try {
            const res = await registerPatient(input);
            toast(`${input.full_name} registered • ${res.gestational_weeks} weeks • ${res.follow_ups_scheduled} check-in call(s) scheduled`);
            onClose();
            router.push(`/patients/${res.id}`);
          } catch (err) {
            setError(err instanceof ApiError ? err : null);
            toast(errorMessage(err), "error");
          } finally {
            setBusy(false);
          }
        }}
      >
        {error && (
          <p role="alert" className="p-3 rounded-xl bg-critical-container text-on-critical-container text-body-sm">
            {error.message}
          </p>
        )}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-sm">
          <label className="flex flex-col gap-1">
            <span className={label}>Full name</span>
            <input name="full_name" required minLength={2} maxLength={200} className={field} />
          </label>
          <label className="flex flex-col gap-1">
            <span className={label}>Hospital number</span>
            <input name="hospital_number" required maxLength={50} pattern="[A-Za-z0-9/\-_. ]+" placeholder="ABK/0003" className={`${field} font-mono`} />
          </label>
          <label className="flex flex-col gap-1">
            <span className={label}>Phone number</span>
            <input name="phone" type="tel" required maxLength={30} placeholder="0803 000 0000" className={`${field} font-mono`} aria-invalid={!!fieldError("phone")} />
            {fieldError("phone") && <span className="text-body-sm text-critical">{fieldError("phone")}</span>}
          </label>
          <label className="flex flex-col gap-1">
            <span className={label}>Preferred call language</span>
            <select name="language" defaultValue="pcm" className={field}>
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code}>
                  {l.label}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className={label}>Last menstrual period (LMP)</span>
            <input name="lmp" type="date" required max={today} className={field} aria-invalid={!!fieldError("lmp")} />
          </label>
          <label className="flex flex-col gap-1">
            <span className={label}>Date of birth (optional)</span>
            <input name="date_of_birth" type="date" max={today} className={field} />
          </label>
          <label className="flex flex-col gap-1">
            <span className={label}>Gravida (optional)</span>
            <input name="gravida" type="number" min={0} max={30} className={field} />
          </label>
          <label className="flex flex-col gap-1">
            <span className={label}>Parity (optional)</span>
            <input name="parity" type="number" min={0} max={30} className={field} />
          </label>
          <label className="flex flex-col gap-1 sm:col-span-2">
            <span className={label}>Assigned worker</span>
            <select name="assigned_to" defaultValue="" className={field} aria-invalid={!!fieldError("assigned_to")}>
              <option value="">Not assigned yet</option>
              {staff.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.name}
                </option>
              ))}
            </select>
            <span className="text-body-sm text-text-secondary">Her usual nurse or midwife. Her check-in calls are listed under this person. Alerts still go to the whole team. You can change it later on her profile.</span>
            {fieldError("assigned_to") && <span className="text-body-sm text-critical">{fieldError("assigned_to")}</span>}
          </label>
        </div>
        <label className="flex flex-col gap-1">
          <span className={label}>Home address</span>
          <input name="address" maxLength={300} placeholder="Street, area, town" className={field} />
        </label>
        <label className="flex flex-col gap-1">
          <span className={label}>Landmark (helps responders find her)</span>
          <input name="landmark" maxLength={300} placeholder="Opposite the filling station…" className={field} />
        </label>

        <fieldset className="flex flex-col gap-gutter-sm border-t border-outline-variant pt-gutter-sm">
          <legend className={`${label} pb-1`}>Emergency contact (optional)</legend>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-gutter-sm">
            <input name="ec_name" aria-label="Emergency contact name" placeholder="Name" minLength={2} className={field} />
            <input name="ec_relationship" aria-label="Relationship" placeholder="Relationship" maxLength={40} className={field} />
            <input name="ec_phone" type="tel" aria-label="Emergency contact phone" placeholder="Phone" className={`${field} font-mono`} />
          </div>
        </fieldset>

        <fieldset className="flex flex-col gap-2 border-t border-outline-variant pt-gutter-sm">
          <legend className={`${label} pb-1`}>Consent</legend>
          <label className="flex items-start gap-2">
            <input type="checkbox" name="c_data" required className={check} />
            <span className="text-body-sm text-on-surface">She agrees that CareLine may store and use her health information (required).</span>
          </label>
          <label className="flex items-start gap-2">
            <input type="checkbox" name="c_calls" defaultChecked className={check} />
            <span className="text-body-sm text-on-surface">She agrees to receive automated CareLine voice calls.</span>
          </label>
          <label className="flex items-start gap-2">
            <input type="checkbox" name="c_sms" className={check} />
            <span className="text-body-sm text-on-surface">She agrees to receive SMS messages.</span>
          </label>
          <label className="flex items-start gap-2">
            <input type="checkbox" name="c_recording" className={check} />
            <span className="text-body-sm text-on-surface">She agrees that calls may be recorded.</span>
          </label>
          <label className="flex items-center gap-2 pt-1">
            <span className="text-body-sm text-on-surface">Consent given</span>
            <select name="c_method" defaultValue="verbal" className={`${field} w-auto`}>
              <option value="verbal">Verbally</option>
              <option value="written">In writing</option>
            </select>
          </label>
          <label className="flex items-start gap-2 pt-1">
            <input type="checkbox" name="auto" defaultChecked className={check} />
            <span className="text-body-sm text-on-surface">Schedule check-in calls automatically before each antenatal visit.</span>
          </label>
        </fieldset>

        <div className="flex justify-end gap-gutter-sm">
          <button type="button" onClick={onClose} className={button.secondary}>
            Cancel
          </button>
          <button type="submit" disabled={busy} className={button.primary}>
            {busy ? "Registering…" : "Register patient"}
          </button>
        </div>
      </form>
      {node}
    </Dialog>
  );
}
