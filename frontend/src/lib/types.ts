/**
 * CareLine domain types — the shape of the data the frontend expects from the API.
 * When the backend is ready, its responses should match these (or we adapt in lib/api).
 */

/** Visual tone used for status pills. Always paired with a text label (never colour alone). */
export type Tone = "critical" | "warning" | "success" | "info" | "neutral";

export interface Labelled {
  label: string;
  tone: Tone;
}

export interface Facility {
  id: string;
  name: string;
}

export interface CurrentUser {
  id: string;
  name: string;
  initials: string;
  role: string;
  facilityId: string;
  email?: string;
  /** Permission names from GET /hospital/reference, e.g. "staff:manage". */
  permissions: string[];
}

export interface EmergencyContact {
  name: string;
  relationship: string;
  phone: string;
}

export interface PregnancyDetails {
  lmp: string;
  edd: string;
  gestationalAge: string;
  parity: string;
  notes: string;
}

export interface TimelineEvent {
  id: string;
  kind: "alert" | "call" | "appointment" | "missed" | "resolution";
  title: string;
  when: string;
  body: string;
  alertId?: string;
  callId?: string;
}

export interface Patient {
  /** Backend id (UUID), used in links. */
  id: string;
  /** Hospital number shown to staff, e.g. ABK/0001. */
  ref: string;
  name: string;
  phone: string;
  age: number | null;
  sex: "F" | "M";
  location: string;
  address: string;
  assignedWorker: string;
  /** Staff user id behind assignedWorker (profile only). */
  assignedWorkerId?: string | null;
  status: Labelled;
  nextFollowUp: string;
  /** ISO local date-time of the next follow-up, used for sorting. */
  nextFollowUpAt: string;
  /** ISO local date-time of the last update, used for sorting. */
  updatedAt: string;
  programme: string; // e.g. "Antenatal Programme (32 weeks)"
  language: string;
  consent: string;
  /** When it was seen that this number rings her phone. */
  phoneChecked?: string;
  /** She made her own account. */
  selfRegistered?: boolean;
  /** She has not said yet when her baby is due. */
  noPregnancy?: boolean;
  consentFlags?: Partial<Record<"data_processing" | "automated_calls" | "sms" | "call_recording", boolean>>;
  facility: string;
  distanceFromFacility?: string;
  emergencyContact: EmergencyContact;
  pregnancy: PregnancyDetails;
  openAlert?: boolean;
  /** Her last call with CareLine. */
  report?: CaseReport;
  timeline: TimelineEvent[];
}

export type AlertLevel = "critical" | "review";

export interface Alert {
  /** Backend id (UUID), used in links. */
  id: string;
  /** Short readable reference, e.g. ALERT-C2829C10. */
  ref: string;
  patientId: string;
  patientRef: string;
  patientName: string;
  level: AlertLevel;
  category: string;
  title: string;
  symptoms: string;
  symptomChips: string[];
  worker: string;
  status: Labelled; // Unacknowledged / Acknowledged / Resolved
  state: "open" | "acknowledged" | "resolved";
  detected: string;
  source: "call" | "callback_request" | "referral";
  /** Nobody is bringing her: this team must take charge. */
  takeCharge: boolean;
  /** One line on how she gets to a hospital. Danger signs only. */
  gettingThere?: Labelled;
  /** The facility that sent her here, because this one is nearer to her. */
  fromFacility?: string;
  goTo?: { name: string; address: string; phone: string; here: boolean };
  handover?: { facts: [string, string][]; summary: string; fromPhone: string };
  callId?: string;
  callSummary: string;
  ruleCode: string;
  ruleProtocol: string;
  explanation: string;
  excerpt: TranscriptLine[];
  assignedSummary: string; // short line used on the dashboard card
  notes: string[];
  location?: string;
  patientContact?: { phone: string; address: string };
  emergencyContact?: EmergencyContact;
  /** What she said about each complaint, for the person who receives her. */
  said?: { sign: string; words: string; details: string[] }[];
  /** What she was asked about and does not have. */
  denied?: string[];
  /** The next steps for the nurse. */
  toDo?: string[];
  notAsked?: string[];
  why?: string[];
  /** Every step CareLine really took, with its time. */
  done?: { time: string; text: string }[];
  /** What was said on each call to her family. */
  familyCalls?: { id: string; title: string; summary: string; lines: TranscriptLine[] }[];
  /** Something is happening right now: the page keeps itself up to date. */
  live?: boolean;
  /** No phone line is connected: her family's phone rings on the website. */
  noPhoneLine?: boolean;
  notifications?: string[];
}

export interface TranscriptLine {
  /** "system" lines show what the code did at that moment: symptoms recorded, the rules engine's decision. */
  speaker: "assistant" | "patient" | "system";
  label: string;
  time: string;
  text: string;
  flagged?: boolean;
}

/** What a nurse has to know after a call, in one look. */
export interface CaseReport {
  callId: string;
  when: string;
  level: "red" | "amber" | "green" | "undecided" | "none";
  title: string;
  summary: string;
  why: string[];
  ruleIds: string[];
  rules: string[];
  said: { sign: string; words: string; details: string[] }[];
  denied: string[];
  notAsked: string[];
  toDo: string[];
  done: { time: string; text: string }[];
  family: { callId: string; title: string; summary: string; words: string[]; phone: string }[];
  goesTo?: { name: string; address: string; phone: string; here: boolean };
  location: string;
  alertId?: string;
  alertOpen: boolean;
}

export interface CallRecord {
  /** The nurse who talked to her. Not set: it was the AI. */
  nurse?: string;
  report?: CaseReport;
  id: string;
  patientId: string;
  patientName: string;
  direction: "Outbound" | "Inbound";
  when: string;
  duration: string;
  purpose: string;
  outcome: Labelled;
  /** False when she was not reached or the call is still going, so symptoms were not fully checked. */
  completed: boolean;
  /** Set while the call is ringing or going on: what is happening right now, in plain words. */
  live?: { title: string; text: string };
  followUpStatus: Labelled;
  channel: string; // e.g. "Outbound PSTN • Yoruba (Translated to English)"
  transcript: TranscriptLine[];
  summary: string;
  symptoms: Labelled[];
  confidence: number;
  rule?: { code: string; text: string };
  nextStep: string;
  staffReview: string;
  alertId?: string;
  /** False when only the list row is loaded; the transcript is fetched on demand. */
  detailLoaded?: boolean;
}

export type FollowUpQueue = "scheduled" | "completed" | "missed" | "failed" | "awaiting";

export interface FollowUp {
  id: string;
  queue: FollowUpQueue;
  when: string;
  scheduledAt?: string;
  patientId: string;
  patientRef?: string;
  patientName: string;
  purpose: Labelled;
  attempts: string;
  worker: string;
  status: Labelled;
  cancellable?: boolean;
}

export interface NewFollowUpInput {
  patientId: string;
  reason: string;
  /** yyyy-mm-dd, West Africa Time */
  date: string;
  /** HH:mm, West Africa Time */
  time: string;
  /** Staff user id. */
  assignedTo?: string;
}

/** Matches PatientRegisterIn in backend/app/schemas.py. */
export interface NewPatientInput {
  hospital_number: string;
  full_name: string;
  phone: string;
  date_of_birth?: string | null;
  language: "pcm" | "en" | "yo" | "ha" | "ig";
  address: string;
  landmark: string;
  lmp: string;
  gravida?: number | null;
  parity?: number | null;
  emergency_contact?: { name: string; relationship: string; phone: string; language: "pcm" | "en" | "yo" | "ha" | "ig" } | null;
  consent: { data_processing: boolean; automated_calls: boolean; sms: boolean; call_recording: boolean; method: "verbal" | "written" };
  auto_schedule_checkins: boolean;
  /** Staff user id of her usual worker; null = nobody yet. */
  assigned_to?: string | null;
}

export interface Appointment {
  id: string;
  group: "upcoming" | "missed" | "completed";
  patientId: string;
  patientRef: string;
  patientName: string;
  date: string; // ISO date yyyy-mm-dd
  time: string; // HH:mm, or "" until staff set one
  visitType: string;
  reminder: Labelled;
}

export interface StaffMember {
  id: string;
  name: string;
  email: string;
  role: string;
  roleCode?: string;
  rolePrimary?: boolean;
  status: "Active" | "Invited" | "Disabled";
  mfa?: boolean;
}

export interface FacilitySettings {
  facilityName: string;
  /** HH:mm, West Africa Time */
  checkinTime: string;
  languages: string[]; // codes
  smsEscalation: boolean;
  voice: string; // id, see VOICES in api/map.ts
  phone: string;
  address: string;
  latitude: number | null;
  longitude: number | null;
}

export interface DashboardStats {
  kpis: {
    totalRegistered: number;
    actively: { total: number; anc: number; pnc: number };
    callsCompleted: { total: number; responseRate: string };
    pendingFollowUps: { total: number; nextBatch: string };
    missedCalls: number;
    openAlerts: { total: number; critical: number; review: number };
  };
  activity: { day: string; completed: number; missed: number; today?: boolean }[];
  routineNoAlert: number;
  answerRate: string;
  avgCallDuration: string;
  medianAlertReview: string;
  recentCalls: { patientName: string; purpose: string; time: string; outcome: Labelled }[];
  /** Data for the dashboard charts (all computed from real records). */
  charts: {
    /** a = check-in calls attempted, b = calls answered. */
    days: { label: string; a: number; b: number; highlight?: boolean }[];
    weeks: { label: string; a: number; b: number; highlight?: boolean }[];
    answeredLast7: number;
    /** % change in answered calls vs the 7 days before; null when there is nothing to compare. */
    answeredTrend: number | null;
    dueToday: number;
    trimesters: { t1: number; t2: number; t3: number; postnatal: number };
    languages: { label: string; short: string; value: number }[];
  };
}

export interface ReportsData {
  range: string;
  completionRate: { value: string; detail: string };
  responseRate: { value: string; detail: string };
  missedFollowUps: { value: string; detail: string };
  medianResolution: { value: string; detail: string };
  alertCategories: { label: string; count: number; percent: number; color: "primary" | "secondary-berry" | "berry-accent" | "warning" }[];
  facilities: { name: string; calls: number; response: string; avgResolve: string }[];
}

/* ----- Mother (patient mobile) portal ----- */

export interface PregnancyJourney {
  week: number;
  day: number;
  trimester: 1 | 2 | 3;
  edd: string;
  daysToGo: number;
  /** 0–1, share of the 280-day pregnancy completed. */
  progress: number;
}

/** General, clinician-reviewable week-by-week information (not personal medical advice). */
export interface BabyWeek {
  week: number;
  fruit: string;
  length: string;
  weight: string;
  baby: string;
  mom: string;
  tip: string;
}

export interface MotherHome {
  firstName: string;
  /** "unknown": she made her own account and has not said yet when her baby is due. */
  stage: "unknown" | "pregnant" | "born";
  /** Only when the baby is born. */
  bornOn?: string;
  /** Whom CareLine rings for her, and whether they have joined. */
  contact?: { firstName: string; joined: boolean };
  journey: PregnancyJourney;
  hospital: string;
  nextAppointment: { when: string; where: string; /** yyyy-mm-dd */ date?: string };
  upcomingCall: { when: string; phoneHint: string };
  reminders: { icon: string; text: string; urgent?: boolean }[];
  recentActivity: { title: string; when: string }[];
}

export interface MotherHistoryItem {
  id: string;
  kind: "completed" | "missed" | "reminder" | "notified";
  badge: Labelled;
  when: string;
  title: string;
  body: string;
}

export interface MotherProfile {
  name: string;
  phone: string;
  language: string; // code
  address: string;
  emergencyName: string;
  emergencyPhone: string;
}

export interface MotherSupport {
  careLinePhone: string;
  facilityName: string;
  facilityAddress: string;
  facilityPhone: string;
  emergencyText: string;
}
