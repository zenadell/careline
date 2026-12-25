/**
 * CareLine API — actions (browser side): sign-in, forms and buttons.
 * Every request goes through the /api proxy with the CSRF header (client-http.ts).
 */
import type { FollowUp, NewFollowUpInput, NewPatientInput } from "../types";
import type { BAlertNote, BAlertRow, BAppointment, BCallDetail, BFollowUp, BHelp, BLanguage, BLastFamilyCall, BLoginResult, BRinging, BRole, BSettings, BVoice, BWanted, BWithAi, BWhoAnswers } from "./backend";
import type { AdminCallSettings } from "./admin";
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
export const setFacilityCalls = (id: string, input: { voice?: BVoice; checkin_time?: string; languages?: BLanguage[] }) => call<unknown>("PATCH", `/admin/hospitals/${id}`, input);
export const saveCallSettings = (input: Partial<Omit<AdminCallSettings, "updated_at">>) => call<AdminCallSettings>("PATCH", "/admin/call-settings", input);
export const wakeVoiceAgent = () => call<{ seconds: number }>("POST", "/admin/voice-agent/wake");
/** Gives a new temporary password, shown once. It must be changed at the next sign-in. */
export const resetUserPassword = (id: string) => call<{ temporary_password: string }>("POST", `/admin/users/${id}/reset-password`);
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

/* ---------- Signing in with a phone number: the mother, and the person CareLine rings for her ---------- */

export type PhonePortal = "mother" | "family";
/** Signing in: 404 when the number has no account. `isNew`, a mother who makes her account: 409 when it already has one. */
export const requestOtp = (portal: PhonePortal, phone: string, isNew = false) =>
  call<{ message: string; by_sms: boolean }>("POST", `/${portal}/otp/request`, isNew ? { phone, new: true } : { phone });
/** `account: false`: the code was right, but nobody has an account with this number yet. The proof makes one, without a second code. */
export const verifyOtp = (portal: PhonePortal, phone: string, code: string) =>
  call<{ account: true } | { account: false; proof: string }>("POST", `/${portal}/otp/verify`, { phone, code });
export const getClinics = () => call<{ id: string; name: string; area: string }[]>("GET", "/mother/clinics");
export interface MotherSignUp {
  phone: string;
  proof: string;
  full_name: string;
  clinic_id: string;
  contact: { name: string; relationship: string; phone: string };
  agrees: true;
}
export const signUpMother = (input: MotherSignUp) => call<{ ok: true }>("POST", "/mother/signup", input);
export const tellMyPregnancy = (kind: "due" | "period" | "born", day: string) => call<unknown>("POST", "/mother/pregnancy", { kind, day });
/** The secret of a link that signs in the person CareLine rings for her. */
export const inviteFamily = () => call<{ token: string; name: string; phone: string }>("POST", "/mother/family/invite");
export const joinFamily = (token: string) => call<{ ok: true }>("POST", "/family/join", { token });
export const phoneLogout = (portal: PhonePortal) => call<{ ok: true }>("POST", `/${portal}/logout`);

/* ---------- Their calls, answered in this browser while there is no phone line ---------- */

export interface CallPass {
  url: string;
  token: string;
  /** Seconds it may ring at the other end first. */
  rings_for?: number;
  /** The nurse comes on a call that is already going on. She is silent until the AI has said who is there, and has left. */
  joins?: boolean;
}
export const ringingCall = (portal: PhonePortal) => call<{ ringing: boolean; nurse?: string | null; about?: string | null; last?: BLastFamilyCall | null }>("GET", `/${portal}/call`);
export const answerCall = (portal: PhonePortal) => call<CallPass>("POST", `/${portal}/call/answer`);
export const declineCall = (portal: PhonePortal) => call<{ ok: true }>("POST", `/${portal}/call/decline`);

/** Ringing this phone while the page is closed (components/mother/closedRing.ts). */
export type RingPortal = PhonePortal | "hospital";
const ringAt = (portal: RingPortal) => (portal === "hospital" ? "/hospital/phone/ring" : `/${portal}/ring`);
export const ringKey = (portal: RingPortal) => call<{ key: string }>("GET", ringAt(portal));
export const ringThisPhone = (portal: RingPortal, phone: { endpoint: string; p256dh: string; auth: string; show: boolean }) => call<{ ok: true }>("PUT", ringAt(portal), phone);

/* ---------- The clinic's own phone ---------- */

export const callsAtTheClinic = (canTalk: boolean) => call<{ ringing: BRinging[]; wanted: BWanted[]; with_ai?: BWithAi[] }>("GET", `/hospital/phone?can_talk=${canTalk}`);
export const pickUp = (callId: string) => call<CallPass>("POST", `/hospital/phone/${callId}/answer`);
export const letAiAnswer = (callId: string) => call<{ ok: boolean }>("POST", `/hospital/phone/${callId}/let-ai`);
export const ringPatient = (patientId: string) => call<CallPass & { call_id: string }>("POST", "/hospital/phone/call", { patient_id: patientId });
/** She is in danger and on the line with the AI: this nurse comes on the same call. */
export const joinHerCall = (alertId: string) => call<CallPass & { call_id: string }>("POST", `/hospital/phone/join/${alertId}`);
/** Also asked when she has hung up: `talked` tells whether she had picked up. */
export const nurseHangsUp = (callId: string) => call<{ talked: boolean }>("POST", `/hospital/phone/${callId}/hang-up`);
export const saveCallNote = (callId: string, text: string) => call<{ ok: true }>("POST", `/hospital/phone/${callId}/note`, { text });
export const setWhoAnswers = (answers: BWhoAnswers) => call<{ answers: BWhoAnswers }>("POST", "/hospital/phone/who-answers", { answers });

/* ---------- She needs help now ---------- */

/** The emergency line, from her own app. */
export const callForHelp = () => call<CallPass>("POST", "/mother/call/help");
/** Where her phone is, for the call she is on: CareLine finds the nearest hospital with it. */
export const sharePosition = (lat: number, lng: number, accuracy: number) => call<{ ok: true }>("POST", "/mother/call/where", { lat, lng, accuracy });
export const helpStatus = () => call<BHelp>("GET", "/mother/help");

/* ---------- Patients ---------- */

export const registerPatient = (input: NewPatientInput) =>
  call<{ id: string; edd: string; gestational_weeks: number; follow_ups_scheduled: number }>("POST", "/hospital/patients", input);
/** The nurse has rung the number and her phone rang. */
export const markPhoneChecked = (patientId: string) => call<{ phone_checked_at: string }>("POST", `/hospital/patients/${patientId}/phone-checked`);
export const tellPregnancy = (patientId: string, kind: "due" | "period" | "born", day: string) => call<unknown>("POST", `/hospital/patients/${patientId}/pregnancy`, { kind, day });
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
/** A patient is open on the screen: the AI may be asked to call her in a moment, so it wakes up now. */
export const getAiReady = () => call<{ ok: true }>("POST", "/hospital/phone/ready");
/** `already`: her phone was ringing or she was talking, and this is that call. */
export const callNow = (patientId: string) => call<{ call_id: string; already: boolean }>("POST", `/hospital/patients/${patientId}/call-now`);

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
export const resetStaffPassword = (userId: string) => call<{ temporary_password: string; note: string }>("POST", `/hospital/staff/${userId}/reset-password`);
export const updateStaff = (userId: string, input: { role?: BRole; is_active?: boolean }) => call<{ ok: true }>("PATCH", `/hospital/staff/${userId}`, input);

/* ---------- Appointments ---------- */

/** Move a visit. Its reminder call moves with it. */
export const rescheduleAppointment = async (id: string, date: string, time: string) =>
  mapAppointment(await call<BAppointment>("PATCH", `/hospital/appointments/${id}`, { date, ...(time ? { time } : {}) }));
export const markAppointment = async (id: string, status: "attended" | "missed") =>
  mapAppointment(await call<BAppointment>("PATCH", `/hospital/appointments/${id}`, { status }));

/* ---------- Facility settings ---------- */

export const saveFacilitySettings = (input: Partial<Pick<BSettings, "checkin_time" | "languages" | "sms_escalation" | "voice" | "phone" | "address" | "latitude" | "longitude">>) =>
  call<BSettings>("PATCH", "/hospital/settings", input);

/* ---------- Mother ---------- */

export const saveMotherLanguage = (language: string) => call<{ ok: true }>("PATCH", "/mother/profile", { language });
export const requestNurseCallback = () => call<{ ok: true; expected_within_minutes: number; message: string }>("POST", "/mother/callback-request", {});
/** She pressed a call button, and this page could not start the call: her nurses are asked to ring her. */
export const tellClinicItFailed = () => call<{ ok: true }>("POST", "/mother/callback-request", { could_not_call: true });
