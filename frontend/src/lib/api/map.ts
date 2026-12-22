/**
 * Pure functions that turn backend responses into the shapes the screens use.
 * Safe to import from both server and client code.
 */
import type {
  Alert,
  Appointment,
  CallRecord,
  FollowUp,
  FollowUpQueue,
  Labelled,
  Patient,
  StaffMember,
  TimelineEvent,
  TranscriptLine,
} from "../types";
import type { BAlertDetail, BAlertRow, BAppointment, BCallDetail, BCallRow, BFollowUp, BLanguage, BPatientDetail, BPatientRow, BRole, BStaff } from "./backend";

/* ---------- Formatting (all times shown in West Africa Time) ---------- */

const TZ = "Africa/Lagos";

export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Intl.DateTimeFormat("en-GB", { timeZone: TZ, day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date(iso));
}

export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Intl.DateTimeFormat("en-GB", { timeZone: TZ, hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date(iso));
}

/** "2027-03-09" → "09 Mar 2027" (date-only values carry no time zone). */
export function fmtDate(isoDate: string | null | undefined): string {
  if (!isoDate) return "—";
  return new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", day: "2-digit", month: "short", year: "numeric" }).format(new Date(`${isoDate.slice(0, 10)}T00:00:00Z`));
}

/** "Tuesday, 22 December 2026" in Lagos. */
export function longDateLagos(): string {
  return new Intl.DateTimeFormat("en-GB", { timeZone: TZ, weekday: "long", day: "numeric", month: "long", year: "numeric" }).format(new Date());
}

/** "Good morning" / "Good afternoon" / "Good evening" by Lagos time. */
export function greetingLagos(): string {
  const h = Number(new Intl.DateTimeFormat("en-GB", { timeZone: TZ, hour: "numeric", hour12: false }).format(new Date()));
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

/** Today's date in Lagos as yyyy-mm-dd. */
export function todayLagos(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
}

export function initials(name: string): string {
  return name
    .replace(/\(.*?\)/g, "")
    .split(/\s+/)
    .filter((w) => /^[A-Za-z]/.test(w) && !/^(dr|mrs?|ms)\.?$/i.test(w))
    .map((w) => w[0]!.toUpperCase())
    .slice(0, 2)
    .join("");
}

export const LANGUAGES: { code: BLanguage; label: string }[] = [
  { code: "pcm", label: "Pidgin English" },
  { code: "en", label: "English" },
  { code: "yo", label: "Yoruba" },
  { code: "ha", label: "Hausa" },
  { code: "ig", label: "Igbo" },
];
export const languageLabel = (code: string) => LANGUAGES.find((l) => l.code === code)?.label ?? code;

export const ROLES: { code: BRole; label: string }[] = [
  { code: "hospital_admin", label: "Facility Admin" },
  { code: "clinician", label: "Clinician" },
  { code: "nurse", label: "Nurse" },
  { code: "viewer", label: "Viewer (read-only)" },
];
export const roleLabel = (code: string | null | undefined) => ROLES.find((r) => r.code === code)?.label ?? code ?? "—";

export const RESOLUTION_ACTIONS: { code: string; label: string }[] = [
  { code: "advised_clinic_visit", label: "Advised clinic visit" },
  { code: "referred_to_hospital", label: "Referred to hospital" },
  { code: "ambulance_dispatched", label: "Ambulance dispatched" },
  { code: "home_visit", label: "Home visit" },
  { code: "patient_reached_stable", label: "Patient reached — stable" },
  { code: "unable_to_reach", label: "Unable to reach patient" },
  { code: "false_alarm", label: "False alarm" },
  { code: "other", label: "Other" },
];
export const resolutionLabel = (code: string | null | undefined) => RESOLUTION_ACTIONS.find((r) => r.code === code)?.label ?? code ?? "";

/** "severe_headache" → "Severe headache". Used when the reference list is not loaded. */
export const humanize = (code: string) => (code ? code.charAt(0).toUpperCase() + code.slice(1).replace(/_/g, " ") : "");

/** Short, readable reference for a UUID, e.g. ALERT-C2829C10. */
export const shortRef = (prefix: string, id: string) => `${prefix}-${id.slice(0, 8).toUpperCase()}`;

/* ---------- Patients ---------- */

function patientStatus(status: string, pregnancy?: string | null): Labelled {
  if (status !== "active") return { label: "Paused", tone: "neutral" };
  if (pregnancy === "delivered") return { label: "Active • Post-discharge", tone: "success" };
  return { label: "Active • Antenatal", tone: "info" };
}

function ageFrom(dob: string | null | undefined): number | null {
  if (!dob) return null;
  const d = new Date(dob);
  const now = new Date();
  let a = now.getFullYear() - d.getFullYear();
  if (now < new Date(now.getFullYear(), d.getMonth(), d.getDate())) a--;
  return a;
}

const nextFollowUpAt = (iso: string | null) => (iso ? { nextFollowUp: fmtDateTime(iso), nextFollowUpAt: iso } : EMPTY_FU);

const EMPTY_FU = { nextFollowUp: "Not scheduled", nextFollowUpAt: "9999-12-31T00:00" };

function nextFollowUpFor(fus: BFollowUp[]) {
  const next = fus.filter((f) => f.status === "scheduled").sort((a, b) => a.scheduled_at.localeCompare(b.scheduled_at))[0];
  return next ? { nextFollowUp: fmtDateTime(next.scheduled_at), nextFollowUpAt: next.scheduled_at } : EMPTY_FU;
}

export function mapPatientRow(r: BPatientRow, ctx: { facility: string; staffNames: Map<string, string> }): Patient {
  const weeks = r.gestational_weeks;
  return {
    id: r.id,
    ref: r.hospital_number,
    name: r.full_name,
    phone: r.phone,
    age: r.age,
    sex: "F",
    location: r.area ?? "—",
    address: "—",
    assignedWorker: (r.assigned_to && ctx.staffNames.get(r.assigned_to)) || "—",
    status: patientStatus(r.status, r.pregnancy_status),
    ...nextFollowUpAt(r.next_follow_up_at),
    updatedAt: "",
    programme: weeks ? `Antenatal Programme (${weeks} weeks)` : r.pregnancy_status === "delivered" ? "Postnatal Programme" : "Antenatal Programme",
    language: languageLabel(r.language),
    consent: "—",
    facility: ctx.facility,
    emergencyContact: { name: "—", relationship: "", phone: "—" },
    pregnancy: { lmp: "—", edd: fmtDate(r.edd), gestationalAge: weeks ? `${weeks} weeks` : "—", parity: "—", notes: "" },
    openAlert: r.open_alert,
    timeline: [],
  };
}

const TIMELINE_KIND: Record<BPatientDetail["timeline"][number]["kind"], TimelineEvent["kind"]> = {
  registered: "appointment",
  consent: "appointment",
  call: "call",
  alert: "alert",
  resolution: "resolution",
};

const TIMELINE_TITLE: Record<BPatientDetail["timeline"][number]["kind"], string> = {
  registered: "Registered",
  consent: "Consent recorded",
  call: "CareLine call",
  alert: "Clinical alert raised",
  resolution: "Alert resolved",
};

export function mapPatientDetail(d: BPatientDetail, facility: string, staffNames: Map<string, string>): Patient {
  const p = d.patient;
  const pg = d.pregnancies[0];
  const ec = d.emergency_contacts[0];
  const openAlert = d.alerts.some((a) => a.status !== "resolved");
  const consentParts = [
    d.consent.automated_calls ? "Automated calls" : null,
    d.consent.sms ? "SMS" : null,
    d.consent.call_recording ? "Recording" : null,
  ].filter(Boolean);
  const consent = d.consent.data_processing ? (consentParts.length ? `Consent Recorded • ${consentParts.join(", ")}` : "Consent Recorded • Data only") : "Consent pending";
  const address = [p.address, p.landmark].filter(Boolean).join(" • ") || "—";
  const nextAppt = d.appointments.find((a) => a.status === "scheduled");

  return {
    id: p.id,
    ref: p.hospital_number,
    name: p.full_name,
    phone: p.phone,
    age: ageFrom(p.date_of_birth),
    sex: "F",
    location: p.address ?? "—",
    address,
    assignedWorker: (p.assigned_to && staffNames.get(p.assigned_to)) || "Not assigned",
    assignedWorkerId: p.assigned_to,
    status: patientStatus(p.status, pg?.status),
    ...nextFollowUpFor(d.follow_ups),
    updatedAt: d.timeline[0]?.at ?? "",
    programme: pg?.status === "active" ? `Antenatal Programme (${pg.gestational_weeks} weeks)` : pg?.status === "delivered" ? "Postnatal Programme" : "Antenatal Programme",
    language: languageLabel(p.language),
    consent,
    consentFlags: d.consent,
    facility,
    emergencyContact: ec ? { name: ec.name, relationship: ec.relationship, phone: ec.phone } : { name: "—", relationship: "", phone: "—" },
    pregnancy: {
      lmp: fmtDate(pg?.lmp),
      edd: fmtDate(pg?.edd),
      gestationalAge: pg?.gestational_weeks != null ? `${pg.gestational_weeks} weeks` : pg?.status === "delivered" ? `Delivered ${fmtDate(pg.delivery_date)}` : "—",
      parity: pg ? `G${pg.gravida ?? "?"} P${pg.parity ?? "?"}` : "—",
      notes: nextAppt
        ? `Next ${nextAppt.kind.toUpperCase()} contact #${nextAppt.contact_number} on ${fmtDate(nextAppt.date)}${nextAppt.time ? ` at ${nextAppt.time}` : ""}.`
        : "No upcoming clinic contacts scheduled.",
    },
    openAlert,
    timeline: d.timeline.map((e, i) => {
      const missed = e.kind === "call" && /no_answer|failed/.test(e.text);
      return {
        id: `${e.kind}-${i}`,
        kind: missed ? "missed" : TIMELINE_KIND[e.kind],
        title: missed ? "Missed CareLine call" : TIMELINE_TITLE[e.kind],
        when: fmtDateTime(e.at),
        body: e.text.replace(/_/g, " "),
        alertId: e.alert_id,
        callId: e.call_id,
      };
    }),
  };
}

/* ---------- Alerts ---------- */

function alertStatus(a: BAlertRow): Labelled {
  if (a.status === "resolved") return { label: `Resolved${a.resolution_action ? ` • ${resolutionLabel(a.resolution_action)}` : ""}`, tone: "success" };
  if (a.status === "acknowledged") return { label: "Acknowledged", tone: "info" };
  return { label: "Unacknowledged", tone: a.severity === "red" ? "critical" : "warning" };
}

export function mapAlertRow(a: BAlertRow, ctx: { staffNames: Map<string, string> }): Alert {
  const explanation = a.explanation.join(" ");
  const first = a.explanation[0] ?? "Danger sign reported";
  const [titlePart] = first.split(":");
  const worker = a.assigned_to ? (ctx.staffNames.get(a.assigned_to) ?? "Assigned") : "Unassigned";
  return {
    id: a.id,
    ref: shortRef("ALERT", a.id),
    patientId: a.patient_id ?? "",
    patientRef: a.hospital_number ?? "Unregistered caller",
    patientName: a.patient_name ?? "Unknown caller",
    level: a.severity === "red" ? "critical" : "review",
    category: a.source === "callback_request" ? "Callback request" : a.severity === "red" ? "Danger sign — urgent" : "Needs clinical review",
    title: titlePart,
    symptoms: titlePart,
    symptomChips: [],
    worker,
    status: alertStatus(a),
    state: a.status,
    detected: fmtDateTime(a.created_at),
    source: a.source,
    callId: a.call_id ?? undefined,
    callSummary: explanation,
    ruleCode: a.matched_rules.join(", ") || "—",
    ruleProtocol: "—",
    explanation,
    excerpt: [],
    assignedSummary: `${worker} • ${alertStatus(a).label}`,
    notes: [],
  };
}

/** The same words for the same symptom, recorded more than once in a call, are shown once. */
function uniqueQuotes<T extends { code: string; patient_words: string }>(symptoms: T[]): T[] {
  return [...new Map(symptoms.filter((s) => s.patient_words).map((s) => [`${s.code}|${s.patient_words}`, s])).values()];
}

export function mapAlertDetail(a: BAlertDetail, call: BCallDetail | null, ctx: { staffNames: Map<string, string>; symptomLabels?: Record<string, string> }): Alert {
  const base = mapAlertRow(a, ctx);
  const label = (c: string) => ctx.symptomLabels?.[c] ?? humanize(c);
  const present = call?.symptoms.filter((s) => s.present) ?? [];
  const codes = [...new Set(present.map((s) => s.code))];
  return {
    ...base,
    patientRef: a.patient?.hospital_number ?? base.patientRef,
    symptoms: codes.map(label).join(", ") || base.symptoms,
    symptomChips: codes.map(label),
    callSummary: a.call?.summary || (a.request_reason ? `She wrote: “${a.request_reason}”` : base.callSummary),
    ruleProtocol: a.assessment?.rules_version ?? "—",
    explanation: a.assessment?.explanation.join(" ") || base.explanation,
    excerpt: uniqueQuotes(present).map((s) => ({ speaker: "patient" as const, label: `Patient • ${label(s.code)}`, time: fmtTime(s.at), text: s.patient_words, flagged: true })),
    notes: [...a.notes.map((n) => `${n.text}\n— ${n.author}, ${fmtDateTime(n.at)}`), ...(a.resolution_note ? [`Resolution: ${a.resolution_note}`] : [])],
    location: a.call?.location ? `${a.call.location}${a.call.location_matched ? " (matches address on file)" : a.call.location_matched === false ? " (does not match address on file)" : ""}` : undefined,
    patientContact: a.patient
      ? { phone: a.patient.phone, address: [a.patient.address, a.patient.landmark].filter(Boolean).join(" • ") || "—" }
      : undefined,
    emergencyContact: a.emergency_contact ?? undefined,
    notifications: a.notifications.map((n) => `${humanize(n.channel)} → ${n.recipient} (${n.status})`),
  };
}

/* ---------- Calls ---------- */

const CALL_OUTCOME: Record<BCallRow["status"], Labelled> = {
  queued: { label: "Queued", tone: "neutral" },
  ringing: { label: "Ringing", tone: "info" },
  in_progress: { label: "In progress", tone: "info" },
  completed: { label: "Completed", tone: "success" },
  no_answer: { label: "No answer", tone: "warning" },
  failed: { label: "Failed", tone: "critical" },
};

const CALL_PURPOSE: Record<BCallRow["call_type"], string> = {
  checkin: "Routine check-in",
  family_alert: "Family alert",
  emergency: "Emergency call",
};

function duration(c: BCallRow) {
  const s = c.duration_seconds;
  if (s == null) return "—";
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export function mapCallRow(c: BCallRow, alertByCall: Map<string, BAlertRow>): CallRecord {
  const alert = alertByCall.get(c.id);
  return {
    id: c.id,
    patientId: c.patient_id ?? "",
    patientName: c.patient_name ?? "Unregistered caller",
    direction: c.direction === "outbound" ? "Outbound" : "Inbound",
    when: fmtDateTime(c.created_at),
    duration: duration(c),
    purpose: CALL_PURPOSE[c.call_type] ?? humanize(c.call_type),
    outcome: CALL_OUTCOME[c.status] ?? { label: humanize(c.status), tone: "neutral" },
    completed: c.status === "completed",
    followUpStatus: alert
      ? alert.status === "resolved"
        ? { label: "Alert resolved", tone: "success" }
        : { label: alert.severity === "red" ? "Urgent alert open" : "Review alert open", tone: alert.severity === "red" ? "critical" : "warning" }
      : { label: c.status === "no_answer" || c.status === "failed" ? "Retry per schedule" : "No action needed", tone: "neutral" },
    channel: `${c.direction === "outbound" ? "Outbound" : "Inbound"} • ${humanize(c.provider)}`,
    transcript: [],
    summary: "",
    symptoms: [],
    confidence: 0,
    nextStep: "",
    staffReview: alert ? alertStatus(alert).label : "Not required",
    alertId: alert?.id,
    detailLoaded: false,
  };
}

export function mapCallDetail(c: BCallDetail, alertByCall: Map<string, BAlertRow>, symptomLabels?: Record<string, string>): CallRecord {
  const row = mapCallRow(c, alertByCall);
  const label = (code: string) => symptomLabels?.[code] ?? humanize(code);
  const last = c.assessments[c.assessments.length - 1];
  // The assistant can record the same symptom several times in one call: show each once, and a "yes" always wins over a "no".
  const present = c.symptoms.filter((s) => s.present);
  const reported = new Set(present.map((s) => s.code));
  const denied = new Set(c.symptoms.filter((s) => !reported.has(s.code)).map((s) => s.code));
  const transcript: TranscriptLine[] = c.transcript.map((t, i) => {
    const patient = /user|patient|caller/i.test(t.role ?? "");
    return { speaker: patient ? "patient" : "assistant", label: patient ? "Patient" : t.role === "system" ? "System" : "CareLine", time: t.at ? fmtTime(t.at) : `#${i + 1}`, text: t.text ?? "" };
  });
  const words: TranscriptLine[] = uniqueQuotes(present).map((s) => ({ speaker: "patient", label: `Patient • ${label(s.code)}`, time: fmtTime(s.at), text: s.patient_words, flagged: last?.level === "red" || last?.level === "amber" }));
  const conf = c.symptoms.length ? Math.round((c.symptoms.reduce((n, s) => n + s.confidence, 0) / c.symptoms.length) * 100) : 0;
  const level = last?.level;
  return {
    ...row,
    channel: `${row.channel} • ${languageLabel(c.language)}${c.location ? ` • Location: ${c.location}` : ""}`,
    transcript: [...transcript, ...words],
    summary: c.summary || (c.status === "completed" ? "No summary recorded." : "The call did not connect."),
    symptoms: [
      ...[...reported].map((code): Labelled => ({ label: label(code), tone: level === "red" ? "critical" : "warning" })),
      ...[...denied].map((code): Labelled => ({ label: `${label(code)} — denied`, tone: "neutral" })),
    ],
    confidence: conf,
    rule: last && last.matched_rules.length ? { code: last.matched_rules.join(", "), text: last.explanation.join(" ") } : undefined,
    nextStep:
      level === "red"
        ? "Contact the patient now and arrange urgent assessment."
        : level === "amber"
          ? "Review the reported symptoms and call the patient back today."
          : c.status === "completed"
            ? "Continue routine follow-up schedule."
            : "The scheduler will retry; consider calling the patient directly.",
    detailLoaded: true,
  };
}

/* ---------- Follow-ups ---------- */

const FU_QUEUE: Record<BFollowUp["status"], FollowUpQueue> = {
  scheduled: "scheduled",
  dispatching: "scheduled",
  in_progress: "scheduled",
  completed: "completed",
  no_answer: "missed",
  failed: "failed",
  blocked: "failed",
  cancelled: "awaiting",
};

const FU_STATUS: Record<BFollowUp["status"], Labelled> = {
  scheduled: { label: "Scheduled", tone: "info" },
  dispatching: { label: "Dialling", tone: "info" },
  in_progress: { label: "In progress", tone: "info" },
  completed: { label: "Completed", tone: "success" },
  no_answer: { label: "No answer", tone: "warning" },
  failed: { label: "Failed", tone: "critical" },
  blocked: { label: "Blocked", tone: "critical" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

export function mapFollowUp(f: BFollowUp, staffNames?: Map<string, string>): FollowUp {
  return {
    id: f.id,
    queue: FU_QUEUE[f.status] ?? "awaiting",
    when: fmtDateTime(f.scheduled_at),
    scheduledAt: f.scheduled_at,
    patientId: f.patient_id,
    patientRef: f.hospital_number ?? "",
    patientName: f.patient_name ?? "Patient",
    purpose: { label: f.reason || (f.call_type === "family_alert" ? "Family alert" : "Check-in call"), tone: f.call_type === "family_alert" ? "warning" : "info" },
    attempts: f.attempts ? `${f.attempts} attempt${f.attempts > 1 ? "s" : ""}` : "—",
    worker: (f.assigned_to && staffNames?.get(f.assigned_to)) || "—",
    status: f.last_error && f.status !== "scheduled" ? { ...FU_STATUS[f.status], label: `${FU_STATUS[f.status].label} • ${f.last_error}` } : FU_STATUS[f.status],
    cancellable: f.status === "scheduled",
  };
}

/* ---------- Appointments ---------- */

const REMINDER: Record<BAppointment["reminder_status"], Labelled> = {
  queued: { label: "Call queued", tone: "info" },
  sent: { label: "Call completed", tone: "success" },
  failed: { label: "Not reached", tone: "warning" },
  none: { label: "No reminder call", tone: "neutral" },
};

export function mapAppointment(a: BAppointment): Appointment {
  return {
    id: a.id,
    group: a.status === "attended" ? "completed" : a.status === "missed" ? "missed" : "upcoming",
    patientId: a.patient_id,
    patientRef: a.hospital_number,
    patientName: a.patient_name,
    date: a.date,
    time: a.time ?? "",
    visitType: `${a.kind === "anc" ? "Antenatal" : "Postnatal"} visit #${a.contact_number}${a.gestational_week ? ` (${a.gestational_week} weeks)` : ""}`,
    reminder: REMINDER[a.reminder_status],
  };
}

/* ---------- Staff ---------- */

export function mapStaff(s: BStaff): StaffMember {
  return {
    id: s.user_id,
    name: s.full_name,
    email: s.email ?? "Hidden (admins only)",
    role: roleLabel(s.role),
    roleCode: s.role,
    rolePrimary: s.role === "hospital_admin",
    status: s.is_active ? "Active" : "Disabled",
    mfa: s.mfa_enabled,
  };
}
