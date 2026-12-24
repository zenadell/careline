export interface NavItem {
  href: string;
  label: string;
  icon: string;
  /** Which live count to show as a badge. */
  badge?: "alerts" | "pending";
}

export interface NavSection {
  title: string;
  items: NavItem[];
}

export const hospitalNav: NavSection[] = [
  {
    title: "Menu",
    items: [
      { href: "/overview", label: "Dashboard", icon: "space_dashboard" },
      { href: "/patients", label: "Patients", icon: "pregnant_woman" },
      { href: "/alerts", label: "Clinical Alerts", icon: "e911_emergency", badge: "alerts" },
    ],
  },
  {
    title: "Care",
    items: [
      { href: "/follow-ups", label: "Follow-ups", icon: "phone_callback" },
      { href: "/calls", label: "Calls", icon: "call_log" },
      { href: "/appointments", label: "Appointments", icon: "calendar_month" },
    ],
  },
  {
    title: "Facility",
    items: [
      { href: "/reports", label: "Reports", icon: "monitoring" },
      { href: "/settings", label: "Team & Settings", icon: "settings" },
    ],
  },
];

export const adminNav: NavSection[] = [
  {
    title: "Menu",
    items: [
      { href: "/admin", label: "Dashboard", icon: "space_dashboard" },
      { href: "/admin/facilities", label: "Facilities", icon: "local_hospital", badge: "pending" },
      { href: "/admin/call-settings", label: "Call settings", icon: "phone_in_talk" },
      { href: "/admin/users", label: "Users", icon: "group" },
    ],
  },
  {
    title: "Governance",
    items: [{ href: "/admin/audit", label: "Audit Log", icon: "verified_user" }],
  },
];

/** Exact match for portal home pages, prefix match for the rest. */
export function isActive(pathname: string, href: string) {
  if (href === "/admin" || href === "/overview") return pathname === href;
  return pathname === href || pathname.startsWith(`${href}/`);
}
