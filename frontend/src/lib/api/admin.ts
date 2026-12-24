/**
 * Server-side reads for the platform admin portal (/admin/*).
 * Admins see facilities, accounts, service health and the audit log — never patient records.
 */
import { cache } from "react";
import type { BLanguage, BVoice } from "./backend";
import { backendGet } from "./server-http";

export type FacilityStatus = "pending" | "approved" | "suspended" | "rejected";

export interface AdminStats {
  calls: Record<string, number>;
  alerts: Record<string, number>;
  hospitals: Partial<Record<FacilityStatus, number>>;
  follow_ups: Record<string, number>;
  calls_last_24h: number;
  patients_active: number;
  pregnancies_active: number;
  median_minutes_to_ack: number | null;
}

export interface AdminFacility {
  id: string;
  name: string;
  slug: string;
  status: FacilityStatus;
  facility_type: string;
  state: string;
  lga: string | null;
  address: string;
  phone: string;
  email: string;
  voice: BVoice;
  checkin_time: string;
  languages: BLanguage[];
  created_at: string;
  approved_at: string | null;
  patients: number;
  open_alerts: number;
  calls: number;
}

export interface AdminUser {
  id: string;
  email: string;
  full_name: string;
  kind: string;
  is_active: boolean;
  mfa_enabled: boolean;
  locked: boolean;
  last_login_at: string | null;
  memberships: { hospital: string; role: string; active: boolean }[];
}

/** How CareLine calls, for every facility (admin page "Call settings"). */
export interface AdminCallSettings {
  automatic_calls: boolean;
  ring_minutes: number;
  tries: number;
  retry_minutes: number;
  clinic_sounds: boolean;
  small_sounds: boolean;
  jokes: boolean;
  /** server: on LiveKit's server. computer: beside the backend. */
  agent_place: "computer" | "server";
  updated_at: string | null;
}

export interface AdminServices {
  database: { ok: boolean };
  telephony: { provider: string; configured: boolean; calls: Record<string, number>; calls_last_24h: number };
  sms: { codes: boolean; alerts: boolean; sent: number; last_error: string | null };
  scheduler: { enabled: boolean; last_run: string | null; last_error: string | null; dispatched: number };
  voice_agent: { place: AdminCallSettings["agent_place"]; service_token_set: boolean };
  rules_engine: { version: string };
}

export interface AuditEntry {
  id: number;
  at: string;
  actor_type: string;
  actor_id: string | null;
  hospital_id: string | null;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  ip: string | null;
  details: Record<string, unknown> | null;
}

interface BMeAdmin {
  portal: string;
  user: { id: string; email: string; full_name: string };
}

const get = <T,>(path: string) => backendGet<T>(path, { portal: "admin" });

export const getAdminMe = cache(async () => {
  const me = await get<BMeAdmin>("/auth/me");
  return me.user;
});
export const getAdminStats = cache(() => get<AdminStats>("/admin/stats"));
export const listFacilities = cache((status?: FacilityStatus) => get<AdminFacility[]>(`/admin/hospitals${status ? `?status=${status}` : ""}`));
export const listAdminUsers = cache(() => get<AdminUser[]>("/admin/users"));
export const getServices = cache(() => get<AdminServices>("/admin/services"));
export const getCallSettings = cache(() => get<AdminCallSettings>("/admin/call-settings"));
export const listAudit = cache((limit = 200) => get<AuditEntry[]>(`/admin/audit?limit=${limit}`));

export const FACILITY_TYPES: { code: string; label: string }[] = [
  { code: "primary_health_centre", label: "Primary health centre" },
  { code: "general_hospital", label: "General hospital" },
  { code: "teaching_hospital", label: "Teaching hospital" },
  { code: "private_hospital", label: "Private hospital" },
  { code: "maternity_home", label: "Maternity home" },
  { code: "other", label: "Other" },
];
export const facilityTypeLabel = (code: string) => FACILITY_TYPES.find((t) => t.code === code)?.label ?? code;
