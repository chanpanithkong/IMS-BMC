import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

const LOCALES = new Set(["en", "km", "zh"]);

export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;
  if (pathname.startsWith("/api/") || pathname.startsWith("/_next/") || pathname.startsWith("/favicon")) {
    return NextResponse.next();
  }
  const segments = pathname.split("/");
  const maybeLocale = segments[1];
  if (LOCALES.has(maybeLocale)) {
    const rest = "/" + segments.slice(2).join("/");
    const url = request.nextUrl.clone();
    url.pathname = rest === "/" ? "/" : rest.replace(/\/+$/, "") || "/";
    const res = NextResponse.rewrite(url);
    res.cookies.set("ims_admin_locale", maybeLocale, { path: "/", sameSite: "lax" });
    return res;
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico|api/).*)"],
};
