import type { NextConfig } from "next";

// Where the CareLine backend runs (see backend/README.md). Server-side setting only.
const BACKEND = process.env.CARELINE_API_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  // The browser calls /api/v1/... on this site; Next forwards it to the backend.
  // Same origin, so the backend's httpOnly session cookie works without CORS.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${BACKEND}/api/:path*` }];
  },
  // Hide the floating Next.js dev badge (it overlapped the mobile tab bar).
  devIndicators: false,
  // Let phones on the same Wi-Fi (e.g. an iPhone opening http://192.168.0.94:3000)
  // load the dev server's JavaScript. Without this the page shows but never responds.
  allowedDevOrigins: ["192.168.0.94", "192.168.*.*", "10.*.*.*"],
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
