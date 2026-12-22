/**
 * CareLine API — page reads (server side).
 *
 * Pages call these while rendering; each one asks the real backend
 * (backend/API.md) and turns the answer into the shapes in lib/types.ts.
 * Buttons and forms use lib/api/actions.ts instead (browser side).
 *
 * Where the backend has no endpoint yet, the function says so and returns a
 * safe empty value; the missing piece is listed in frontend/BACKEND_NEEDS.md.
 */
import { cache } from "react";
import type {
  Alert,
  Appointment,
  BabyWeek,
  CallRecord,
  CurrentUser,
  DashboardStats,
  Facility,
  FacilitySettings,
  FollowUp,
  FollowUpQueue,
  MotherHistoryItem,
  MotherHome,
  MotherProfile,
  MotherSupport,
  Patient,
  ReportsData,
  StaffMember,
} from "../types";
import { babyWeeks } from "../content/babyWeeks";
import type { BAlertDetail, BAlertRow, BCallDetail, BCallRow, BDashboard, BFollowUp, BMe, BMotherMe, BPatientDetail, BPatientRow, BStaff } from "./backend";
import {
  LANGUAGES,
  ROLES,
  fmtDate,
  fmtDateTime,
  initials,
  mapAlertDetail,
  mapAlertRow,
  mapCallDetail,
  mapCallRow,
  mapFollowUp,
  mapPatientDetail,
  mapPatientRow,
  mapStaff,
  roleLabel,
  todayLagos,
} from "./map";
import { backendGet } from "./server-http";

const isUuid = (s: string) => /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(s);

/* ---------- Raw reads, de-duplicated within one page render ---------- */

const hospital = <T,>(path: string) => backendGet<T>(path, { portal: "hospital" });

const rawMe = cache(() => hospital<BMe>("/auth/me"));
const rawReference = cache(() =>
  hospital<{ symptom_codes: Record<string, string>; resolution_actions: string[]; rules_version: string; permissions: string[] }>("/hospital/reference"),
);
const rawDashboard = cache(() => hospital<BDashboard>("/hospital/dashboard"));
const rawPatients = cache(() => hospital<BPatientRow[]>("/hospital/patients?limit=200"));
const rawAlerts = cache((status: "active" | "all") => hospital<BAlertRow[]>(`/hospital/alerts?status=${status}`));
const rawCalls = cache(() => hospital<BCallRow[]>("/hospital/calls"));
const rawFollowUps = cache(() => hospital<BFollowUp[]>("/hospital/follow-ups"));
const rawStaff = cache(() => hospital<BStaff[]>("/hospital/staff"));

async function facilityName() {
  const me = await rawMe();
  return me.facilities?.find((f) => f.id === me.hospital_id)?.name ?? "Your facility";
}

async function staffNames() {
  return new Map((await rawStaff()).map((s) => [s.user_id, s.full_name]));
}

async function patientRefs() {
  return new Map((await rawPatients()).map((p) => [p.id, p.hospital_number]));
}

async function alertsByCall() {
  return new Map((await rawAlerts("all")).map((a) => [a.call_id, a]));
}

/* ---------- Session / shell ---------- */

export async function getCurrentUser(): Promise<CurrentUser> {
  const [me, ref] = await Promise.all([rawMe(), rawReference()]);
  const name = me.user?.full_name ?? "Staff member";
  return {
    id: me.user?.id ?? "",
    name: name.replace(/\s*\(.*\)$/, ""),
    initials: initials(name),
    role: roleLabel(me.role),
    facilityId: me.hospital_id ?? "",
    email: me.user?.email,
    permissions: ref.permissions,
  };
}

export async function getFacilities(): Promise<Facility[]> {
  const me = await rawMe();
  return (me.facilities ?? []).map((f) => ({ id: f.id, name: f.name }));
}

export async function getOpenAlertCount(): Promise<number> {
  return (await rawAlerts("active")).length;
}

/* ---------- Hospital portal ---------- */

const DAY = 86_400_000;
const lagosDay = (iso: string) => new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Lagos" }).format(new Date(iso));
const pct = (n: number, d: number) => (d ? `${((n / d) * 100).toFixed(1)}%` : "—");
const median = (xs: number[]) => {
  if (!xs.length) return null;
  const s = [...xs].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};
const minutes = (ms: number | null) => (ms == null ? "—" : ms < 3_600_000 ? `${Math.max(1, Math.round(ms / 60_000))}m` : `${(ms / 3_600_000).toFixed(1)}h`);
const isMissed = (c: BCallRow) => c.status === "no_answer" || c.status === "failed";

export async function getDashboard(): Promise<DashboardStats> {
  const [d, patients, calls, fus, alerts] = await Promise.all([rawDashboard(), rawPatients(), rawCalls(), rawFollowUps(), rawAlerts("all")]);
  const today = todayLagos();
  const checkins = calls.filter((c) => c.call_type !== "family_alert");
  const todays = checkins.filter((c) => lagosDay(c.created_at) === today);
  const doneToday = todays.filter((c) => c.status === "completed").length;
  const finishedToday = todays.filter((c) => c.status === "completed" || isMissed(c)).length;
  const now = Date.now();

  const activity = Array.from({ length: 7 }, (_, i) => {
    const day = new Date(now - (6 - i) * DAY);
    const key = lagosDay(day.toISOString());
    const dayCalls = checkins.filter((c) => lagosDay(c.created_at) === key);
    return {
      day: new Intl.DateTimeFormat("en-GB", { timeZone: "Africa/Lagos", weekday: "short" }).format(day),
      completed: dayCalls.filter((c) => c.status === "completed").length,
      missed: dayCalls.filter(isMissed).length,
      today: key === today,
    };
  });

  const finished = checkins.filter((c) => c.status === "completed" || isMissed(c));
  const durations = checkins
    .filter((c) => c.status === "completed" && c.started_at && c.ended_at)
    .map((c) => new Date(c.ended_at!).getTime() - new Date(c.started_at!).getTime());
  const avg = durations.length ? durations.reduce((a, b) => a + b, 0) / durations.length / 1000 : null;
  const review = median(alerts.filter((a) => a.acknowledged_at).map((a) => new Date(a.acknowledged_at!).getTime() - new Date(a.created_at).getTime()));
  const scheduled = fus.filter((f) => f.status === "scheduled").sort((a, b) => a.scheduled_at.localeCompare(b.scheduled_at));
  const openPatients = new Set(alerts.filter((a) => a.status !== "resolved" && a.patient_id).map((a) => a.patient_id));
  const red = d.open_alerts.red ?? 0;
  const amber = d.open_alerts.amber ?? 0;
  const pnc = patients.filter((p) => p.status === "active" && p.pregnancy_status === "delivered").length;

  // Chart data: calls per day (7) and per week (8), trimester mix, languages.
  const bucket = (from: number, to: number) => {
    const inside = checkins.filter((c) => {
      const t = new Date(c.created_at).getTime();
      return t >= from && t < to;
    });
    return { a: inside.filter((c) => c.status === "completed" || isMissed(c)).length, b: inside.filter((c) => c.status === "completed").length };
  };
  const startOfToday = new Date(`${today}T00:00:00+01:00`).getTime();
  const weeks = Array.from({ length: 8 }, (_, i) => {
    const end = startOfToday + DAY - (7 - i) * 7 * DAY;
    const start = end - 7 * DAY;
    return {
      label: new Intl.DateTimeFormat("en-GB", { timeZone: "Africa/Lagos", day: "numeric", month: "short" }).format(new Date(start + DAY / 2)),
      ...bucket(start, end),
      highlight: i === 7,
    };
  });
  const last7 = bucket(startOfToday + DAY - 7 * DAY, startOfToday + DAY).b;
  const prev7 = bucket(startOfToday + DAY - 14 * DAY, startOfToday + DAY - 7 * DAY).b;
  const activePatients = patients.filter((p) => p.status === "active");
  const tri = { t1: 0, t2: 0, t3: 0, postnatal: 0 };
  for (const p of activePatients) {
    if (p.pregnancy_status === "delivered") tri.postnatal++;
    else if (p.gestational_weeks != null) tri[p.gestational_weeks < 13 ? "t1" : p.gestational_weeks < 28 ? "t2" : "t3"]++;
  }
  const langCount = new Map<string, number>();
  for (const p of activePatients) langCount.set(p.language, (langCount.get(p.language) ?? 0) + 1);

  return {
    charts: {
      days: activity.map((x) => {
        const done = x.completed;
        return { label: x.day, a: done + x.missed, b: done, highlight: x.today };
      }),
      weeks,
      answeredLast7: last7,
      answeredTrend: prev7 ? Math.round(((last7 - prev7) / prev7) * 1000) / 10 : null,
      dueToday: d.follow_ups_due_today,
      trimesters: tri,
      languages: [...langCount.entries()].map(([code, value]) => ({ label: LANGUAGES.find((l) => l.code === code)?.label ?? code, short: code, value })),
    },
    kpis: {
      totalRegistered: patients.length,
      actively: { total: d.patients_active, anc: d.pregnancies_active, pnc },
      callsCompleted: { total: doneToday, responseRate: pct(doneToday, finishedToday) },
      pendingFollowUps: { total: scheduled.length, nextBatch: scheduled[0] ? fmtDateTime(scheduled[0].scheduled_at) : "—" },
      missedCalls: checkins.filter((c) => isMissed(c) && now - new Date(c.created_at).getTime() < 7 * DAY).length,
      openAlerts: { total: red + amber, critical: red, review: amber },
    },
    activity,
    routineNoAlert: Math.max(0, d.patients_active - openPatients.size),
    answerRate: pct(finished.filter((c) => c.status === "completed").length, finished.length),
    avgCallDuration: avg == null ? "—" : `${Math.floor(avg / 60)}m ${String(Math.round(avg % 60)).padStart(2, "0")}s`,
    medianAlertReview: minutes(review),
    recentCalls: checkins.slice(0, 5).map((c) => {
      const row = mapCallRow(c, new Map());
      return { patientName: row.patientName, purpose: row.purpose, time: fmtDateTime(c.created_at), outcome: row.outcome };
    }),
  };
}

export async function listPatients(): Promise<Patient[]> {
  const [rows, fus, alerts, facility] = await Promise.all([rawPatients(), rawFollowUps(), rawAlerts("active"), facilityName()]);
  const open = new Set(alerts.map((a) => a.patient_id).filter((x): x is string => !!x));
  return rows.map((r) => mapPatientRow(r, { facility, followUps: fus, openAlertPatientIds: open }));
}

export async function getPatient(id: string): Promise<Patient | null> {
  if (!isUuid(id)) return null;
  const [d, facility] = await Promise.all([backendGet<BPatientDetail | null>(`/hospital/patients/${id}`, { portal: "hospital", allow404: true }), facilityName()]);
  return d ? mapPatientDetail(d, facility) : null;
}

export async function listAlerts(status: "active" | "all" = "active"): Promise<Alert[]> {
  const [rows, names, refs] = await Promise.all([rawAlerts(status), staffNames(), patientRefs()]);
  return rows.map((a) => mapAlertRow(a, { staffNames: names, patientRefs: refs }));
}

export async function getAlert(id: string): Promise<Alert | null> {
  if (!isUuid(id)) return null;
  const a = await backendGet<BAlertDetail | null>(`/hospital/alerts/${id}`, { portal: "hospital", allow404: true });
  if (!a) return null;
  const [call, names, ref] = await Promise.all([
    backendGet<BCallDetail | null>(`/hospital/calls/${a.call_id}`, { portal: "hospital", allow404: true }),
    staffNames(),
    rawReference(),
  ]);
  return mapAlertDetail(a, call, { staffNames: names, symptomLabels: ref.symptom_codes });
}

/** The list of calls; the one in `selectedId` (or the newest) comes with its transcript. */
export async function listCalls(selectedId?: string): Promise<CallRecord[]> {
  const [rows, byCall, ref] = await Promise.all([rawCalls(), alertsByCall(), rawReference()]);
  const pick = rows.find((c) => c.id === selectedId) ?? rows[0];
  const detail = pick ? await backendGet<BCallDetail | null>(`/hospital/calls/${pick.id}`, { portal: "hospital", allow404: true }) : null;
  return rows.map((c) => (detail && c.id === detail.id ? mapCallDetail(detail, byCall, ref.symptom_codes) : mapCallRow(c, byCall)));
}

export async function listFollowUps(): Promise<{ items: FollowUp[]; totals: Record<FollowUpQueue, number>; purposes: string[] }> {
  const [rows, refs] = await Promise.all([rawFollowUps(), patientRefs()]);
  const items = rows.map((f) => mapFollowUp(f, refs));
  const totals: Record<FollowUpQueue, number> = { scheduled: 0, completed: 0, missed: 0, failed: 0, awaiting: 0 };
  for (const i of items) totals[i.queue]++;
  return {
    items,
    totals,
    purposes: ["Routine antenatal check-in", "Blood pressure follow-up", "Medication adherence check", "Postnatal check-in", "Missed appointment follow-up"],
  };
}

/** No facility-wide appointments endpoint yet (see BACKEND_NEEDS.md); returns an empty list. */
export async function listAppointments(): Promise<{ items: Appointment[]; totals: Record<Appointment["group"], number>; available: boolean }> {
  return { items: [], totals: { upcoming: 0, missed: 0, completed: 0 }, available: false };
}

const RANGES = [
  { key: "7d", label: "Last 7 Days", days: 7 },
  { key: "30d", label: "Last 30 Days", days: 30 },
  { key: "qtd", label: "Last 90 Days", days: 90 },
] as const;
const CATEGORY_COLORS: ReportsData["alertCategories"][number]["color"][] = ["primary", "secondary-berry", "berry-accent", "warning"];

/** Reports are worked out here from calls, follow-ups and alerts (no reports endpoint yet). */
export async function getAllReports(): Promise<Record<string, ReportsData>> {
  const [calls, fus, alerts, facility] = await Promise.all([rawCalls(), rawFollowUps(), rawAlerts("all"), facilityName()]);
  const now = Date.now();
  const out: Record<string, ReportsData> = {};
  for (const r of RANGES) {
    const since = now - r.days * DAY;
    const inRange = (iso: string) => new Date(iso).getTime() >= since;
    const c = calls.filter((x) => x.call_type !== "family_alert" && inRange(x.created_at));
    const done = c.filter((x) => x.status === "completed").length;
    const missed = c.filter(isMissed).length;
    const f = fus.filter((x) => inRange(x.scheduled_at) && x.status !== "cancelled" && x.status !== "scheduled");
    const fDone = f.filter((x) => x.status === "completed").length;
    const fMissed = f.filter((x) => x.status === "no_answer" || x.status === "failed" || x.status === "blocked").length;
    const a = alerts.filter((x) => inRange(x.created_at));
    const resolveMs = a.filter((x) => x.resolved_at).map((x) => new Date(x.resolved_at!).getTime() - new Date(x.created_at).getTime());
    const groups = new Map<string, number>();
    for (const x of a) {
      const label = (x.explanation[0] ?? "Other").split(":")[0];
      groups.set(label, (groups.get(label) ?? 0) + 1);
    }
    const cats = [...groups.entries()].sort((p, q) => q[1] - p[1]).slice(0, 4);
    out[r.key] = {
      range: r.label,
      completionRate: { value: pct(fDone, f.length), detail: `${fDone} of ${f.length} due check-ins completed` },
      responseRate: { value: pct(done, done + missed), detail: `${done} of ${done + missed} calls answered` },
      missedFollowUps: { value: pct(fMissed, f.length), detail: `${fMissed} missed or failed` },
      medianResolution: { value: minutes(median(resolveMs)), detail: `${resolveMs.length} alert${resolveMs.length === 1 ? "" : "s"} resolved` },
      alertCategories: cats.map(([label, count], i) => ({ label, count, percent: Math.round((count / a.length) * 100), color: CATEGORY_COLORS[i] })),
      facilities: [{ name: facility, calls: c.length, response: pct(done, done + missed), avgResolve: minutes(median(resolveMs)) }],
    };
  }
  return out;
}

export async function getReports(range: string): Promise<ReportsData> {
  const all = await getAllReports();
  return all[range] ?? all["30d"];
}

export async function listStaff(): Promise<{ staff: StaffMember[]; roles: { code: string; label: string }[]; settings: FacilitySettings }> {
  const [rows, facility] = await Promise.all([rawStaff(), facilityName()]);
  return {
    staff: rows.map(mapStaff),
    roles: ROLES,
    // No facility-settings endpoint yet (see BACKEND_NEEDS.md): these mirror the backend's current defaults.
    settings: {
      facilityName: facility,
      callWindow: "Check-in calls at 10:00 WAT",
      languages: LANGUAGES.map((l) => l.label).join(", "),
      smsEscalation: true,
    },
  };
}

/* ---------- Mother portal ---------- */

const rawMother = cache(() => backendGet<BMotherMe>("/mother/me", { portal: "mother" }));

async function motherRecord() {
  const me = await rawMother();
  return { rec: me.records[0] ?? null, guidance: me.emergency_guidance };
}

function journeyFrom(edd: string | undefined, weeks: number | null | undefined, trimester: 1 | 2 | 3 | null | undefined) {
  if (!edd) return { week: weeks ?? 0, day: 0, trimester: trimester ?? 1, edd: "—", daysToGo: 0, progress: 0 };
  const today = new Date(`${todayLagos()}T00:00:00Z`).getTime();
  const daysToGo = Math.max(0, Math.round((new Date(`${edd}T00:00:00Z`).getTime() - today) / DAY));
  const along = Math.min(280, Math.max(0, 280 - daysToGo));
  return {
    week: weeks ?? Math.floor(along / 7),
    day: along % 7,
    trimester: trimester ?? (along < 13 * 7 ? 1 : along < 28 * 7 ? 2 : 3),
    edd: fmtDate(edd),
    daysToGo,
    progress: along / 280,
  };
}

const APPT_KIND = { anc: "Antenatal", pnc: "Postnatal" } as const;

export async function getMotherHome(): Promise<MotherHome> {
  const { rec, guidance } = await motherRecord();
  const pg = rec?.pregnancies.find((p) => p.status === "active") ?? rec?.pregnancies[0];
  const appt = rec?.upcoming_appointments[0];
  const lastCall = rec?.calls[0];
  return {
    firstName: rec?.first_name ?? "there",
    journey: journeyFrom(pg?.edd, pg?.weeks, pg?.trimester),
    hospital: rec?.facility.name ?? "your clinic",
    nextAppointment: appt
      ? { when: fmtDate(appt.date), where: `${APPT_KIND[appt.kind]} visit #${appt.contact_number} • ${rec!.facility.name}`, date: appt.date }
      : { when: "Not booked yet", where: rec?.facility.name ?? "Your clinic" },
    // No "next scheduled call" in /mother/me yet (see BACKEND_NEEDS.md).
    upcomingCall: { when: "Your clinic will call you", phoneHint: "CareLine calls your registered phone" },
    reminders: [
      { icon: "medication", text: "Take your iron and folic acid tablets every day, as your clinic told you." },
      ...(guidance[0] ? [{ icon: "emergency", text: guidance[0], urgent: true }] : []),
    ],
    recentActivity: lastCall
      ? [{ title: lastCall.summary, when: fmtDateTime(lastCall.date) }]
      : [{ title: "No calls yet", when: "Your first CareLine check-in is coming soon" }],
  };
}

/** General week-by-week information. Static content kept in the frontend (not patient data). */
export async function getBabyWeeks(): Promise<BabyWeek[]> {
  return babyWeeks;
}

export async function getMotherHistory(): Promise<MotherHistoryItem[]> {
  const { rec } = await motherRecord();
  return (rec?.calls ?? []).map((c, i) => {
    const missed = c.status === "no_answer" || c.status === "failed";
    const notified = !missed && /nurse|health worker|go to|clinic will/i.test(c.summary);
    return {
      id: `call-${i}`,
      kind: missed ? "missed" : notified ? "notified" : c.status === "completed" ? "completed" : "reminder",
      badge: missed
        ? { label: "Missed Call", tone: "warning" }
        : notified
          ? { label: "Nurse Notified", tone: "critical" }
          : c.status === "completed"
            ? { label: "Completed", tone: "success" }
            : { label: "In progress", tone: "info" },
      when: fmtDateTime(c.date),
      title: c.type === "emergency" ? "Emergency call" : "CareLine check-in call",
      body: c.summary,
    };
  });
}

/** /mother/me only gives a first name; the rest needs a profile endpoint (BACKEND_NEEDS.md). */
export async function getMotherProfile(): Promise<{ profile: MotherProfile; languages: string[]; editable: boolean }> {
  const { rec } = await motherRecord();
  return {
    profile: { name: rec?.first_name ?? "", phone: "", language: "", address: "", emergencyName: "", emergencyPhone: "" },
    languages: LANGUAGES.map((l) => l.label),
    editable: false,
  };
}

export async function getMotherSupport(): Promise<MotherSupport> {
  const { rec, guidance } = await motherRecord();
  return {
    // No CareLine hotline number in the API yet (BACKEND_NEEDS.md); falls back to the clinic's phone.
    careLinePhone: rec?.facility.phone ?? "112",
    facilityName: rec?.facility.name ?? "Your clinic",
    facilityAddress: rec?.facility.address ?? "",
    facilityPhone: rec?.facility.phone ?? "112",
    emergencyText: guidance.join(" "),
  };
}
