import { NextRequest, NextResponse } from "next/server";
import { encodeSession, operatorAuthRequired, readSession, sessionCookieName } from "../../lib/operator-session";

export const runtime = "nodejs";

export async function GET(request: NextRequest) {
  if (!operatorAuthRequired()) return NextResponse.json({ authenticated: true, id: "local-demo", workspace_id: "demo" });
  const token = readSession(request);
  if (!token) return NextResponse.json({ authenticated: false }, { status: 401 });
  return validate(token);
}

async function validate(token: string) {
  try {
    const configured = process.env.API_BASE_URL || "http://127.0.0.1:8000";
    const base = /^https?:\/\//.test(configured) ? configured : `http://${configured}`;
    const response = await fetch(`${base.replace(/\/$/, "")}/api/v1/operator/me`, {
      headers: { Authorization: `Bearer ${token}`, ...(process.env.API_KEY ? { "X-API-Key": process.env.API_KEY } : {}) },
      cache: "no-store", signal: AbortSignal.timeout(5000),
    });
    if (!response.ok) return NextResponse.json({ authenticated: false }, { status: 401 });
    return NextResponse.json({ authenticated: true, ...(await response.json()) });
  } catch { return NextResponse.json({ message: "Identity service unavailable" }, { status: 503 }); }
}

export async function POST(request: NextRequest) {
  if (!operatorAuthRequired()) return NextResponse.json({ authenticated: true });
  if (!process.env.SESSION_SECRET || process.env.SESSION_SECRET.length < 32)
    return NextResponse.json({ message: "Session configuration unavailable" }, { status: 503 });
  const body = await request.json().catch(() => ({}));
  if (typeof body.token !== "string" || body.token.length < 24 || body.token.length > 512)
    return NextResponse.json({ message: "Invalid token" }, { status: 400 });
  const validated = await validate(body.token);
  if (!validated.ok) return validated;
  const result = NextResponse.json(await validated.json());
  result.cookies.set(sessionCookieName(), encodeSession(body.token), {
    httpOnly: true, secure: process.env.NODE_ENV === "production", sameSite: "strict", path: "/", maxAge: 28800,
  });
  return result;
}

export async function DELETE() {
  const result = NextResponse.json({ authenticated: false });
  result.cookies.delete(sessionCookieName());
  return result;
}
