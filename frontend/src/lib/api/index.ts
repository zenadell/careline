/**
 * CareLine API — page reads (server side).
 *
 * Pages call these while rendering; each one asks the real backend
 * (backend/API.md) and turns the answer into the shapes in lib/types.ts.
 * Buttons and forms use lib/api/actions.ts instead (browser side).
 */
import { connection } from "next/server";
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
  MotherHistoryItem,
  MotherHome,
  MotherProfile,
  MotherSupport,
  Patient,
  ReportsData,
  StaffMember,
} from "../types";
import { babyWeeks } from "../content/babyWeeks";
import type { BAlertDetail, BAlertRow, BAppointment, BCallDetail, BCallRow, BDashboard, BFollowUp, BMe, BMotherMe, BMotherProfile, BPatientDetail, BPatientRow, BReport, BSettings, BStaff } from "./backend";
import {
  LANGUAGES,
  ROLES,
  fmtDate,
  fmtDateTime,
  initials,
  mapAlertDetail,
  mapAlertRow,
  mapAppointment,
  mapCallDetail,
  mapCallRow,
  mapFollowUp,
  mapPatientDetail,
  mapPatientRow,
  mapStaff,
  roleLabel,
  todayLagos,
} from "./map";
import { backendGet, backendPage } from "./server-http";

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

async function alertsByCall() {
  return new Map((await rawAlerts("all")).flatMap((a) => (a.call_id ? [[a.call_id, a] as const] : [])));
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
  const [rows, names, facility] = await Promise.all([rawPatients(), staffNames(), facilityName()]);
  return rows.map((r) => mapPatientRow(r, { facility, staffNames: names }));
}

export async function getPatient(id: string): Promise<Patient | null> {
  if (!isUuid(id)) return null;
  const [d, facility, names] = await Promise.all([backendGet<BPatientDetail | null>(`/hospital/patients/${id}`, { portal: "hospital", allow404: true }), facilityName(), staffNames()]);
  return d ? mapPatientDetail(d, facility, names) : null;
}

export async function listAlerts(status: "active" | "all" = "active"): Promise<Alert[]> {
  const [rows, names] = await Promise.all([rawAlerts(status), staffNames()]);
  return rows.map((a) => mapAlertRow(a, { staffNames: names }));
}

/** One page of the active alert queue (red first, oldest first), with the full count. */
export async function listAlertsPage(page: number, pageSize: number): Promise<{ alerts: Alert[]; total: number }> {
  const [{ rows, total }, names] = await Promise.all([backendPage<BAlertRow>("/hospital/alerts?status=active", page, pageSize), staffNames()]);
  return { alerts: rows.map((a) => mapAlertRow(a, { staffNames: names })), total };
}

export async function getAlert(id: string): Promise<Alert | null> {
  if (!isUuid(id)) return null;
  const a = await backendGet<BAlertDetail | null>(`/hospital/alerts/${id}`, { portal: "hospital", allow404: true });
  if (!a) return null;
  const [call, names, ref] = await Promise.all([
    a.call_id ? backendGet<BCallDetail | null>(`/hospital/calls/${a.call_id}`, { portal: "hospital", allow404: true }) : null,
    staffNames(),
    rawReference(),
  ]);
  return mapAlertDetail(a, call, { staffNames: names, symptomLabels: ref.symptom_codes });
}

/**
 * One page of calls (newest first), plus the opened call with its transcript.
 * `opened` is the call in `selectedId` even when it is on another page, and null when it does not exist:
 * never fall back to a different call, because that would show another patient's conversation.
 */
export async function listCallsPage(page: number, pageSize: number, selectedId?: string): Promise<{ calls: CallRecord[]; total: number; opened: CallRecord | null }> {
  const [{ rows, total }, byCall, ref] = await Promise.all([backendPage<BCallRow>("/hospital/calls", page, pageSize), alertsByCall(), rawReference()]);
  const id = selectedId ?? rows[0]?.id;
  const detail = id && isUuid(id) ? await backendGet<BCallDetail | null>(`/hospital/calls/${id}`, { portal: "hospital", allow404: true }) : null;
  const opened = detail && mapCallDetail(detail, byCall, ref.symptom_codes);
  return { calls: rows.map((c) => (c.id === opened?.id ? opened : mapCallRow(c, byCall))), total, opened };
}

/** Follow-up tabs: "all", or the backend statuses in each queue (must match FU_QUEUE in map.ts). */
export const FOLLOW_UP_TABS = ["all", "scheduled", "completed", "missed", "failed", "awaiting"] as const;
export type FollowUpTab = (typeof FOLLOW_UP_TABS)[number];
const TAB_STATUS: Record<Exclude<FollowUpTab, "all">, string> = { scheduled: "scheduled,dispatching,in_progress", completed: "completed", missed: "no_answer", failed: "failed,blocked", awaiting: "cancelled" };
const tabPath = (tab: FollowUpTab) => (tab === "all" ? "/hospital/follow-ups" : `/hospital/follow-ups?status=${TAB_STATUS[tab]}`);

/** One page of follow-ups for a tab, plus the count on every tab (read from X-Total-Count). */
export async function listFollowUpsPage(
  tab: FollowUpTab,
  page: number,
  pageSize: number,
): Promise<{ items: FollowUp[]; total: number; counts: Record<FollowUpTab, number>; purposes: string[] }> {
  const [{ rows, total }, names, ...counts] = await Promise.all([
    backendPage<BFollowUp>(tabPath(tab), page, pageSize),
    staffNames(),
    ...FOLLOW_UP_TABS.map((t) => (t === tab ? null : backendPage<BFollowUp>(tabPath(t), 1, 1))),
  ]);
  return {
    items: rows.map((f) => mapFollowUp(f, names)),
    total,
    counts: Object.fromEntries(FOLLOW_UP_TABS.map((t, i) => [t, t === tab ? total : (counts[i]?.total ?? 0)])) as Record<FollowUpTab, number>,
    purposes: ["Routine antenatal check-in", "Blood pressure follow-up", "Medication adherence check", "Postnatal check-in", "Missed appointment follow-up"],
  };
}

/** Clinic visits from 60 days ago to 300 days ahead. Cancelled visits are left out. */
export async function listAppointments(): Promise<Appointment[]> {
  await connection(); // today's date is only known per request
  const day = (offset: number) => lagosDay(new Date(Date.now() + offset * DAY).toISOString());
  const rows = await hospital<BAppointment[]>(`/hospital/appointments?from=${day(-60)}&to=${day(300)}`);
  return rows.filter((a) => a.status !== "cancelled").map(mapAppointment);
}

const RANGES = [
  { key: "7d", label: "Last 7 Days", days: 7 },
  { key: "30d", label: "Last 30 Days", days: 30 },
  { key: "qtd", label: "Last 90 Days", days: 90 },
] as const;
const CATEGORY_COLORS: ReportsData["alertCategories"][number]["color"][] = ["primary", "secondary-berry", "berry-accent", "warning"];

const rate = (n: number | null) => (n == null ? "—" : `${n.toFixed(1)}%`);

export async function getAllReports(): Promise<Record<string, ReportsData>> {
  const [facility, ...reports] = await Promise.all([facilityName(), ...RANGES.map((r) => hospital<BReport>(`/hospital/reports?days=${r.days}`))]);
  return Object.fromEntries(
    RANGES.map((r, i) => {
      const d = reports[i];
      const n = d.counts;
      const resolution = minutes(d.median_resolution_minutes == null ? null : d.median_resolution_minutes * 60_000);
      return [
        r.key,
        {
          range: r.label,
          completionRate: { value: rate(d.completion_rate), detail: `${n.follow_ups_completed} of ${n.follow_ups_due} due check-ins completed` },
          responseRate: { value: rate(d.response_rate), detail: `${n.calls_answered} of ${n.calls_answered + n.calls_missed} calls answered` },
          missedFollowUps: { value: rate(d.missed_rate), detail: `${n.follow_ups_missed} missed or failed` },
          medianResolution: { value: resolution, detail: `${n.alerts_resolved} alert${n.alerts_resolved === 1 ? "" : "s"} resolved` },
          alertCategories: d.alert_categories
            .slice(0, 4)
            .map((c, j) => ({ label: c.label, count: c.count, percent: Math.round((c.count / n.alerts) * 100), color: CATEGORY_COLORS[j] })),
          facilities: [{ name: facility, calls: n.calls, response: rate(d.response_rate), avgResolve: resolution }],
        },
      ];
    }),
  );
}

export async function getReports(range: string): Promise<ReportsData> {
  const all = await getAllReports();
  return all[range] ?? all["30d"];
}

/** Who picks up when a patient calls. */
export const whoAnswers = async () => (await hospital<BSettings>("/hospital/settings")).answers;

export async function listStaff(): Promise<{ staff: StaffMember[]; roles: { code: string; label: string }[]; settings: FacilitySettings }> {
  const [rows, s] = await Promise.all([rawStaff(), hospital<BSettings>("/hospital/settings")]);
  return {
    staff: rows.map(mapStaff),
    roles: ROLES,
    settings: { facilityName: s.name, checkinTime: s.checkin_time, languages: s.languages, smsEscalation: s.sms_escalation, voice: s.voice, phone: s.phone, address: s.address, latitude: s.latitude, longitude: s.longitude },
  };
}

/** Colleagues who can be given patients and calls. */
export async function listAssignableStaff(): Promise<{ id: string; name: string }[]> {
  return (await rawStaff()).filter((s) => s.is_active && s.role !== "viewer").map((s) => ({ id: s.user_id, name: s.full_name }));
}

/* ---------- Mother portal ---------- */

const rawMother = cache(() => backendGet<BMotherMe>("/mother/me", { portal: "mother" }));

async function motherRecord() {
  await connection(); // her week and countdown depend on today's date
  const me = await rawMother();
  return { rec: me.records[0] ?? null, guidance: me.emergency_guidance, careLinePhone: me.careline_phone };
}

function journeyFrom(edd: string | undefined, weeks: number | null | undefined, trimester: 1 | 2 | 3 | null | undefined, days?: number | null) {
  if (!edd) return { week: weeks ?? 0, day: 0, trimester: trimester ?? 1, edd: "—", daysToGo: 0, progress: 0 };
  const today = new Date(`${todayLagos()}T00:00:00Z`).getTime();
  const daysToGo = Math.max(0, Math.round((new Date(`${edd}T00:00:00Z`).getTime() - today) / DAY));
  const along = Math.min(294, Math.max(0, days ?? 280 - daysToGo));
  return {
    week: weeks ?? Math.floor(along / 7),
    day: along % 7,
    trimester: trimester ?? (along < 13 * 7 ? 1 : along < 28 * 7 ? 2 : 3),
    edd: fmtDate(edd),
    daysToGo,
    progress: Math.min(1, along / 280),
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
    stage: !pg ? "unknown" : pg.status === "delivered" ? "born" : "pregnant",
    contact: rec?.contact ? { firstName: rec.contact.first_name, joined: rec.contact.joined } : undefined,
    bornOn: pg?.delivery_date ? fmtDate(pg.delivery_date) : undefined,
    journey: journeyFrom(pg?.edd, pg?.weeks, pg?.trimester, pg?.days),
    hospital: rec?.facility.name ?? "your clinic",
    nextAppointment: appt
      ? { when: `${fmtDate(appt.date)}${appt.time ? `, ${appt.time}` : ""}`, where: `${APPT_KIND[appt.kind]} visit #${appt.contact_number} • ${rec!.facility.name}`, date: appt.date }
      : { when: "Not booked yet", where: rec?.facility.name ?? "Your clinic" },
    upcomingCall: { when: rec?.next_call_at ? fmtDateTime(rec.next_call_at) : "Your clinic will call you", phoneHint: rec?.rings_here ? "It rings here. Keep this page open." : "CareLine calls your phone. No internet needed." },
    reminders: [
      { icon: "medication", text: "Take your iron and folic acid tablets every day, as your clinic told you." },
      ...(guidance[0] ? [{ icon: "emergency", text: guidance[0], urgent: true }] : []),
    ],
    recentActivity: lastCall
      ? [{ title: lastCall.summary, when: fmtDateTime(lastCall.date) }]
      : [{ title: "No calls yet", when: "Your first CareLine check-in is coming soon" }],
  };
}

/** The nurse who is ringing her right now, by name. */
export const whoRingsHer = async () => (await backendGet<{ nurse: string | null }>("/mother/call", { portal: "mother" })).nurse?.replace(/\s*\(.*\)$/, "") ?? null;

/** General week-by-week information. Static content kept in the frontend (not patient data). */
export async function getBabyWeeks(): Promise<BabyWeek[]> {
  return babyWeeks;
}

export async function getMotherHistory(): Promise<MotherHistoryItem[]> {
  const { rec } = await motherRecord();
  return (rec?.calls ?? []).map((c, i) => {
    const missed = c.status === "no_answer" || c.status === "failed";
    const notified = !missed && !c.by_nurse && /nurse|health worker|go to|clinic will/i.test(c.summary);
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
      title: c.type === "emergency" ? "Your call for help" : c.type === "nurse" ? "Call from your nurse" : "CareLine check-in call",
      body: c.summary,
    };
  });
}

export async function getMotherProfile(): Promise<{ profile: MotherProfile; languages: { code: string; label: string }[] }> {
  const p = await backendGet<BMotherProfile>("/mother/profile", { portal: "mother" });
  const ec = p.emergency_contact;
  return {
    profile: {
      name: p.full_name,
      phone: p.phone,
      language: p.language,
      address: [p.address, p.landmark].filter(Boolean).join(" • ") || "Not recorded",
      emergencyName: ec ? `${ec.name}${ec.relationship ? ` (${ec.relationship})` : ""}` : "Not recorded",
      emergencyPhone: ec?.phone ?? "",
    },
    languages: LANGUAGES.filter((l) => p.languages.includes(l.code) || l.code === p.language),
  };
}

export async function getMotherSupport(): Promise<MotherSupport> {
  const { rec, guidance, careLinePhone } = await motherRecord();
  return {
    // Until a CareLine number is set up, this button rings the clinic.
    careLinePhone: careLinePhone ?? rec?.facility.phone ?? "",
    facilityName: rec?.facility.name ?? "Your clinic",
    facilityAddress: rec?.facility.address ?? "",
    facilityPhone: rec?.facility.phone ?? "",
    emergencyText: guidance.join(" "),
  };
}

/* ---------- The person CareLine rings for her ---------- */

export const getFamily = () =>
  backendGet<{ name: string; for: { first_name: string; relationship: string; clinic: string }[] }>("/family/me", { portal: "family" });
