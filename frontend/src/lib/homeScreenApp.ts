import type { Metadata } from "next";

/**
 * On an iPhone a page can ring while it is closed only after it was added to the Home Screen. The manifest names no start page on purpose:
 * the icon then opens the very page that was added, and for a husband that is the link his wife sent, with its secret.
 */
export const homeScreenApp: Metadata = {
  manifest: "/careline.webmanifest",
  appleWebApp: { capable: true, title: "CareLine" },
  icons: { apple: "/icon-192.png" },
};
