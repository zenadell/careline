import { NextResponse, type NextRequest } from "next/server";

/**
 * Sends visitors without a CareLine session to the right sign-in page before
 * a protected page renders. This only checks that the cookie exists: the
 * backend still checks every request (expired session → sign-in, from server-http.ts).
 */
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const phone = /^\/(mother|family)/.exec(pathname)?.[1];
  if (request.cookies.has(phone ? `careline_${phone}_session` : "careline_session")) return NextResponse.next();
  const login = phone ? `/${phone}/login` : pathname.startsWith("/admin") ? "/admin/login" : "/login";
  const url = new URL(login, request.url);
  url.searchParams.set("next", pathname + search);
  return NextResponse.redirect(url);
}

// Must be written out literally: Next reads it at build time without running this file.
export const config = {
  matcher: [
    "/overview",
    "/patients/:path*",
    "/alerts/:path*",
    "/calls/:path*",
    "/follow-ups/:path*",
    "/appointments/:path*",
    "/reports/:path*",
    "/settings/:path*",
    "/mother",
    "/mother/((?!login|signup).*)",
    "/family",
    "/admin",
    "/admin/((?!login).*)",
  ],
};
