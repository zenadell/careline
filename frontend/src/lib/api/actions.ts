/**
 * CareLine API — actions (browser side): sign-in, forms and buttons.
 * Every request goes through the /api proxy with the CSRF header (client-http.ts).
 */
import type { FollowUp, NewFollowUpInput, NewPatientInput } from "../types";
import type { BAlertNote, BAlertRow, BAppointment, BCallDetail, BFollowUp, BLoginResult, BRole, BSettings } from "./backend";
import { call } from "./client-http";
import { mapAppointment, mapFollowUp } from "./map";

/* ---------- Staff sign-in ---------- */

export const login = (email: string, password: string) => call<BLoginResult>("POST", "/auth/login", { email, password, portal: "hospital" });
export const verifyMfa = (code: string) => call<{ ok: true }>("POST", "/auth/mfa/verify", { code });
export const changePassword = (current_password: string, new_password: string) => call<{ ok: true }>("POST", "/auth/password", { current_password, new_password });
export const logout = () => call<{ ok: true }>("POST", "/auth/logout");
export const mfaSetup = () => call<{ secret: string; otpauth_uri: string }>("POST", "/auth/mfa/setup");
export const mfaEnable = (code: string) => call<{ ok: true }>("POST", "/auth/mfa/enable", { code });

/* ---------- Platform admin ---------- */

export type FacilityAction = "approve" | "suspend" | "reject" | "reinstate";
export type UserAction = "disable" | "enable" | "unlock";
export const facilityAction = (id: string, action: FacilityAction) => call<unknown>("POST", `/admin/hospitals/${id}/${action}`);
export const userAction = (id: string, action: UserAction) => call<unknown>("POST", `/admin/users/${id}/${action}`);
export const verifyAuditChain = () => call<{ ok: boolean; entries: number; broken_at_id: number | null }>("GET", "/admin/audit/verify");

/* ---------- Public facility sign-up ---------- */

export interface FacilitySignupInput {
  name: string;
  facility_type: string;
  address: string;
  state: string;
  lga: string;
  phone: string;
  email: string;
  admin_full_name: string;
  admin_email: string;
  admin_password: string;
}
export const registerFacility = (input: FacilitySignupInput) => call<unknown>("POST", "/hospitals/register", input);

/* ---------- Mother sign-in (one-time code) ---------- */

export const requestOtp = (phone: string) => call<{ message: string; dev_code?: string }>("POST", "/mother/otp/request", { phone });
export const verifyOtp = (phone: string, code: string) => call<{ ok: true }>("POST", "/mother/otp/verify", { phone, code });

/* ---------- Patients ---------- */

export const registerPatient = (input: NewPatientInput) =>
  call<{ id: string; edd: string; gestational_weeks: number; follow_ups_scheduled: number }>("POST", "/hospital/patients", input);
/** Give a patient a usual worker; null takes her off everyone's list. */
export const assignPatientWorker = (patientId: string, userId: string | null) => call<unknown>("PATCH", `/hospital/patients/${patientId}`, { assigned_to: userId });

/* ---------- Follow-ups ---------- */

export async function scheduleFollowUp(input: NewFollowUpInput): Promise<FollowUp> {
  // The form asks for West Africa Time (UTC+1, no daylight saving).
  const f = await call<BFollowUp>("POST", `/hospital/patients/${input.patientId}/follow-ups`, {
    scheduled_at: `${input.date}T${input.time}:00+01:00`,
    reason: input.reason,
    assigned_to: input.assignedTo || null,
  });
  return mapFollowUp(f);
}

export const cancelFollowUp = (id: string) => call<{ ok: true }>("POST", `/hospital/follow-ups/${id}/cancel`);
export const callNow = (patientId: string) => call<BFollowUp>("POST", `/hospital/patients/${patientId}/call-now`);

/* ---------- Alerts ---------- */

export const acknowledgeAlert = (id: string) => call<BAlertRow>("POST", `/hospital/alerts/${id}/acknowledge`);
export const assignAlert = (id: string, userId: string) => call<BAlertRow>("POST", `/hospital/alerts/${id}/assign`, { user_id: userId });
export const addAlertNote = (id: string, text: string) => call<BAlertNote>("POST", `/hospital/alerts/${id}/notes`, { text });
export const resolveAlert = (id: string, action: string, note: string) => call<BAlertRow>("POST", `/hospital/alerts/${id}/resolve`, { action, note });

/* ---------- Calls ---------- */

export const getCallDetail = (id: string) => call<BCallDetail>("GET", `/hospital/calls/${id}`);

/* ---------- Staff ---------- */

export const inviteStaff = (input: { full_name: string; email: string; role: BRole }) =>
  call<{ user_id: string; temporary_password: string | null; note: string }>("POST", "/hospital/staff", input);
export const updateStaff = (userId: string, input: { role?: BRole; is_active?: boolean }) => call<{ ok: true }>("PATCH", `/hospital/staff/${userId}`, input);

/* ---------- Appointments ---------- */

/** Move a visit. Its reminder call moves with it. */
export const rescheduleAppointment = async (id: string, date: string, time: string) =>
  mapAppointment(await call<BAppointment>("PATCH", `/hospital/appointments/${id}`, { date, ...(time ? { time } : {}) }));
export const markAppointment = async (id: string, status: "attended" | "missed") =>
  mapAppointment(await call<BAppointment>("PATCH", `/hospital/appointments/${id}`, { status }));

/* ---------- Facility settings ---------- */

export const saveFacilitySettings = (input: Partial<Pick<BSettings, "checkin_time" | "languages" | "sms_escalation" | "phone" | "address">>) =>
  call<BSettings>("PATCH", "/hospital/settings", input);

/* ---------- Mother ---------- */

export const saveMotherLanguage = (language: string) => call<{ ok: true }>("PATCH", "/mother/profile", { language });
export const requestNurseCallback = () => call<{ ok: true; expected_within_minutes: number; message: string }>("POST", "/mother/callback-request", {});
