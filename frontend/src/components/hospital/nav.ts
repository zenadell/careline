export interface NavItem {
  href: string;
  label: string;
  icon: string;
  badge?: "alerts";
}

export const primaryNav: NavItem[] = [
  { href: "/overview", label: "Overview", icon: "dashboard" },
  { href: "/patients", label: "Patients", icon: "group" },
  { href: "/follow-ups", label: "Follow-ups", icon: "phone_callback" },
  { href: "/calls", label: "Calls", icon: "call" },
  { href: "/alerts", label: "Clinical Alerts", icon: "notification_important", badge: "alerts" },
  { href: "/appointments", label: "Appointments", icon: "calendar_month" },
  { href: "/reports", label: "Reports & Analytics", icon: "analytics" },
];

export const secondaryNav: NavItem[] = [
  { href: "/settings", label: "Team & Settings", icon: "manage_accounts" },
];
