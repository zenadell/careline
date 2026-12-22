/**
 * Raw response shapes of the CareLine backend (backend/API.md, backend/app/api/*.py).
 * Only lib/api/* uses these; screens use the friendlier types in lib/types.ts.
 */

export type BLanguage = "pcm" | "en" | "yo" | "ha" | "ig";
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

export interface BAlertRow {
  id: string;
  patient_id: string | null;
  patient_name: string | null;
  call_id: string;
  severity: "red" | "amber";
  status: "open" | "acknowledged" | "resolved";
  explanation: string[];
  assigned_to: string | null;
  created_at: string;
  acknowledged_at: string | null;
  resolved_at: string | null;
  resolution_action: string;
}

export interface BAlertDetail extends BAlertRow {
  resolution_note: string | null;
  patient: { id: string; full_name: string; phone: string; address: string | null; landmark: string | null; hospital_number: string } | null;
  emergency_contact: { name: string; relationship: string; phone: string } | null;
  call: { id: string; call_type: string; summary: string | null; location: string | null; caller_phone: string | null; location_matched: boolean | null };
  assessment: { level: string; rules_version: string; matched_rules: string[]; explanation: string[] };
  notifications: { channel: string; recipient: string; status: string }[];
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
  edd?: string;
  pregnancy_status?: "active" | "delivered" | "closed";
  gestational_weeks?: number | null;
}

export interface BCallRow {
  id: string;
  patient_id: string | null;
  patient_name: string | null;
  direction: "outbound" | "inbound";
  call_type: "checkin" | "family_alert" | "emergency";
  status: "queued" | "ringing" | "in_progress" | "completed" | "no_answer" | "failed";
  provider: string;
  outcome: string | null;
  created_at: string;
  started_at: string | null;
  ended_at: string | null;
}

export interface BCallDetail extends BCallRow {
  caller_phone: string | null;
  language: BLanguage;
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
  emergency_contacts: { name: string; relationship: string; phone: string; language: BLanguage }[];
  consent: Partial<Record<"data_processing" | "automated_calls" | "sms" | "call_recording", boolean>>;
  appointments: { id: string; kind: "anc" | "pnc"; contact_number: number; gestational_week: number | null; date: string; status: "scheduled" | "attended" | "missed" | "cancelled" }[];
  follow_ups: BFollowUp[];
  calls: BCallRow[];
  alerts: BAlertRow[];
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
    pregnancies: { edd: string; status: string; delivery_date: string | null; weeks: number | null; trimester: 1 | 2 | 3 | null }[];
    upcoming_appointments: { date: string; kind: "anc" | "pnc"; contact_number: number }[];
    calls: { date: string; type: string; status: string; summary: string }[];
  }[];
  emergency_guidance: string[];
}
