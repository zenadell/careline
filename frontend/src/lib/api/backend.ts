/**
 * Raw response shapes of the CareLine backend (backend/API.md, backend/app/api/*.py).
 * Only lib/api/* uses these; screens use the friendlier types in lib/types.ts.
 */

export type BLanguage = "pcm" | "en" | "yo" | "ha" | "ig";
export type BVoice = "en-ke-podcaster-1" | "en-za-csagent-7";
export type BRole = "hospital_admin" | "clinician" | "nurse" | "viewer";

export interface BMe {
  portal: "hospital" | "admin" | "mother";
  mfa_verified: boolean;
  user?: { id: string; email: string; full_name: string; kind: string; mfa_enabled: boolean; must_change_password: boolean };
  hospital_id?: string | null;
  role?: BRole | null;
  facilities?: { id: string; name: string; role: BRole }[];
}

export interface BLoginResult {
  mfa_required: boolean;
  mfa_setup_required: boolean;
  must_change_password: boolean;
}

/** What her family said when CareLine rang them. "": not rung. "hospital": the nearer hospital has taken charge instead. */
export type BFamily = "" | "waiting" | "calling" | "coming" | "cannot" | "not_reached" | "hospital";
/** The same at this moment. "silent": their CareLine page is closed and may not ring, so nothing can be heard there. */
export type BFamilyNow = BFamily | "talking" | "silent";

/** What CareLine is doing for her after a danger sign (GET /mother/help). */
export type BHelp =
  | { active: false }
  | {
      active: true;
      since: string;
      can_go: boolean | null;
      family: BFamilyNow;
      family_name: string | null;
      staff_called: boolean;
      nurse_seen: boolean;
      also_asked: string[];
      hospital: { name: string; address: string | null; phone: string | null };
    };

/** What the nearest hospital gets about a patient of another facility, and nothing else of her file. */
export interface BHandover {
  name: string;
  phone: string;
  age: number | null;
  weeks: number | null;
  delivered_on: string | null;
  language: BLanguage;
  location: string;
  summary: string;
  said: { sign: string; words: string }[];
  contact: { name: string; relationship: string; phone: string } | null;
  from: { name: string; phone: string };
}

export interface BAlertRow {
  id: string;
  patient_id: string | null;
  patient_name: string | null;
  hospital_number: string | null;
  /** "callback_request": the mother asked for a call back, so there is no call or assessment. */
  source: "call" | "callback_request" | "referral";
  /** A danger sign: she can come by herself, or not. null: she has not said it yet. */
  can_go: boolean | null;
  family: BFamily;
  /** Nobody is bringing her: the staff must take charge, since then. */
  take_over_at: string | null;
  /** "referral": the facility that sent her here, because this one is nearer to her. */
  from_facility: string | null;
  matched_rules: string[];
  call_id: string | null;
  severity: "red" | "amber";
  status: "open" | "acknowledged" | "resolved";
  explanation: string[];
  assigned_to: string | null;
  created_at: string;
  acknowledged_at: string | null;
  resolved_at: string | null;
  resolution_action: string;
}

export interface BAlertNote {
  id: string;
  text: string;
  author: string;
  at: string;
}

export interface BAlertDetail extends BAlertRow {
  resolution_note: string | null;
  request_reason: string | null;
  notes: BAlertNote[];
  patient: { id: string; full_name: string; phone: string; address: string | null; landmark: string | null; hospital_number: string } | null;
  emergency_contact: { name: string; relationship: string; phone: string } | null;
  call: { id: string; call_type: string; summary: string | null; location: string | null; caller_phone: string | null; location_matched: boolean | null } | null;
  go_to: { name: string; address: string | null; phone: string | null; here: boolean } | null;
  handover: BHandover | null;
  assessment: { level: string; rules_version: string; matched_rules: string[]; explanation: string[] } | null;
  notifications: { channel: string; recipient: string; status: string }[];
  /** Her complaints as the rules engine saw them. null: she was not asked, or did not know. */
  said: { code: string; sign: string; words: string; strong: boolean | null; still_there: boolean | null; since: string; sure: boolean }[];
  /** The next steps for the nurse, from what has really happened so far. */
  to_do: string[];
  not_asked: string[];
  why: string[];
  /** Every step CareLine really took, with its time. */
  done: { at: string; text: string; call_id: string | null }[];
  /** Every time her family was rung for this case. */
  family_calls: { id: string; at: string; answered_at: string | null; ended_at: string | null; status: string; summary: string | null; transcript: { role?: string; text?: string; at?: string }[] }[];
  /** True while calls ring on /mother and /family instead of on real phones. */
  no_phone_line: boolean;
}

/** On the family's page, after a call about her: until her clinic closes the case. */
export interface BLastFamilyCall {
  at: string;
  about: string;
  picked_up: boolean;
  coming: boolean;
  told: string[];
  rings_again: boolean;
  go_to: { name: string; address: string | null; phone: string | null };
}

export interface BDashboard {
  hospital: { id: string; name: string };
  patients_active: number;
  pregnancies_active: number;
  open_alerts: Partial<Record<"red" | "amber", number>>;
  follow_ups_due_today: number;
  calls_today: number;
  recent_alerts: BAlertRow[];
}

export interface BPatientRow {
  id: string;
  hospital_number: string;
  full_name: string;
  phone: string;
  language: BLanguage;
  status: "active" | "inactive";
  age: number | null;
  /** Town only; the full address is on the patient profile. */
  area: string | null;
  self_registered: boolean;
  assigned_to: string | null;
  next_follow_up_at: string | null;
  open_alert: boolean;
  edd?: string;
  pregnancy_status?: "active" | "delivered" | "closed";
  gestational_weeks?: number | null;
}

export interface BCallRow {
  id: string;
  patient_id: string | null;
  patient_name: string | null;
  direction: "outbound" | "inbound";
  /** nurse: a nurse rings her. An emergency call can be picked up by a nurse or by the AI. */
  call_type: "checkin" | "family_alert" | "emergency" | "nurse";
  /** Who of the staff talks to her. Null: the AI does. */
  nurse: string | null;
  /** It rings at the clinic now. If nobody picks up, the AI does. */
  rings_clinic: boolean;
  status: "queued" | "ringing" | "in_progress" | "completed" | "no_answer" | "failed";
  provider: string;
  outcome: string | null;
  language: BLanguage;
  duration_seconds: number | null;
  created_at: string;
  started_at: string | null;
  ended_at: string | null;
}

/** The whole case in one look, put together by the backend from what was written down (services/case_report.py). */
export interface BReport {
  /** The call it is about. A call to her family tells about hers. */
  call_id: string;
  at: string;
  level: "red" | "amber" | "green" | "undecided" | "none";
  title: string;
  summary: string;
  why: string[];
  rules: string[];
  rule_ids: string[];
  rules_version: string;
  said: BAlertDetail["said"];
  denied: string[];
  not_asked: string[];
  to_do: string[];
  done: BAlertDetail["done"];
  family: { call_id: string; at: string; status: string; answered: boolean; name: string; relationship: string; phone: string; summary: string; words: string[] }[];
  goes_to: { name: string; address: string | null; phone: string | null; here: boolean } | null;
  location: string;
  location_matched: boolean | null;
  alert_id: string | null;
  alert_status: string | null;
}

export interface BCallDetail extends BCallRow {
  report: BReport;
  /** The voice agent is still waking up on its server: her phone does not ring yet. */
  getting_ready: boolean;
  caller_phone: string | null;
  summary: string | null;
  transcript: { role?: string; text?: string; at?: string }[];
  location: string | null;
  location_matched: boolean | null;
  symptoms: { code: string; present: boolean; confidence: number; patient_words: string; at: string }[];
  assessments: { level: string; rules_version: string; matched_rules: string[]; explanation: string[]; clarify: string[]; at: string }[];
}

export interface BFollowUp {
  id: string;
  patient_id: string;
  patient_name: string | null;
  call_type: "checkin" | "family_alert";
  scheduled_at: string;
  status: "scheduled" | "dispatching" | "in_progress" | "completed" | "no_answer" | "failed" | "cancelled" | "blocked";
  attempts: number;
  reason: string;
  last_error: string;
  hospital_number: string | null;
  assigned_to: string | null;
}

export interface BAppointment {
  id: string;
  patient_id: string;
  patient_name: string;
  hospital_number: string;
  kind: "anc" | "pnc";
  contact_number: number;
  gestational_week: number | null;
  date: string;
  /** Null until staff set a time. */
  time: string | null;
  status: "scheduled" | "attended" | "missed" | "cancelled";
  reminder_status: "queued" | "sent" | "failed" | "none";
}

/** A patient who calls, and whose call rings at the clinic now. */
export interface BRinging {
  call_id: string;
  patient_id: string;
  name: string;
  weeks: number | null;
  danger: boolean;
  seconds_left: number;
}

/** She called, and the AI has the call: nobody at the clinic picked up, or the clinic lets the AI answer. */
export interface BWithAi {
  call_id: string;
  patient_id: string;
  name: string;
}

/** A woman in danger who needs a nurse now. `join`: she is on the line with the AI. `call`: her call is over, and nobody has her. */
export interface BWanted {
  alert_id: string;
  need: "join" | "call";
  /** False: a nurse here has taken the case, and has not talked to her yet. */
  rings: boolean;
  name: string;
  patient_id: string | null;
  weeks: number | null;
  signs: string[];
  family: string;
  from_facility: string | null;
  waiting_seconds: number;
}

export type BWhoAnswers = "nurse" | "ai";

export interface BSettings {
  answers: BWhoAnswers;
  name: string;
  checkin_time: string;
  languages: BLanguage[];
  sms_escalation: boolean;
  voice: BVoice;
  phone: string;
  address: string;
  latitude: number | null;
  longitude: number | null;
}

export interface BReport {
  days: number;
  completion_rate: number | null;
  missed_rate: number | null;
  response_rate: number | null;
  median_resolution_minutes: number | null;
  alert_categories: { label: string; count: number }[];
  counts: Record<
    "follow_ups_due" | "follow_ups_completed" | "follow_ups_missed" | "calls" | "calls_answered" | "calls_missed" | "alerts" | "alerts_resolved",
    number
  >;
}

export interface BPatientDetail {
  patient: {
    id: string;
    hospital_number: string;
    full_name: string;
    phone: string;
    date_of_birth: string | null;
    language: BLanguage;
    address: string | null;
    landmark: string | null;
    status: "active" | "inactive";
    assigned_to: string | null;
    phone_checked_at: string | null;
    self_registered: boolean;
  };
  pregnancies: {
    id: string;
    lmp: string;
    edd: string;
    status: "active" | "delivered" | "closed";
    gravida: number | null;
    parity: number | null;
    delivery_date: string | null;
    gestational_weeks: number | null;
  }[];
  emergency_contacts: { name: string; relationship: string; phone: string; language: BLanguage; code_by_sms: boolean }[];
  consent: Partial<Record<"data_processing" | "automated_calls" | "sms" | "call_recording", boolean>>;
  appointments: { id: string; kind: "anc" | "pnc"; contact_number: number; gestational_week: number | null; date: string; time: string | null; status: "scheduled" | "attended" | "missed" | "cancelled" }[];
  follow_ups: BFollowUp[];
  calls: BCallRow[];
  alerts: BAlertRow[];
  no_phone_line: boolean;
  /** Her last call with CareLine. null: she has not spoken with it yet. */
  report: BReport | null;
  timeline: { at: string; kind: "registered" | "consent" | "call" | "alert" | "resolution"; text: string; call_id?: string; alert_id?: string }[];
}

export interface BStaff {
  user_id: string;
  full_name: string;
  email: string | null;
  role: BRole;
  is_active: boolean;
  mfa_enabled: boolean;
}

export interface BMotherMe {
  records: {
    first_name: string;
    facility: { name: string; address: string | null; phone: string | null };
    /** Whom CareLine rings for her. `joined`: they are on CareLine, so their page can ring. */
    contact: { first_name: string; joined: boolean } | null;
    next_call_at: string | null;
    rings_here: boolean;
    pregnancies: { edd: string; days: number | null; status: string; delivery_date: string | null; weeks: number | null; trimester: 1 | 2 | 3 | null }[];
    upcoming_appointments: { date: string; time: string | null; kind: "anc" | "pnc"; contact_number: number }[];
    calls: { date: string; type: string; status: string; summary: string; by_nurse: boolean }[];
  }[];
  emergency_guidance: string[];
  /** The CareLine number, or null when no phone line is set up yet. */
  careline_phone: string | null;
}

export interface BMotherProfile {
  full_name: string;
  phone: string;
  language: BLanguage;
  languages: BLanguage[];
  address: string | null;
  landmark: string | null;
  emergency_contact: { name: string; relationship: string; phone: string } | null;
}
