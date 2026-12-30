import { createHmac, timingSafeEqual } from "node:crypto";
import { NextRequest } from "next/server";

const cookieName = "hiver_operator";
const lifetimeSeconds = 60 * 60 * 8;

export function operatorAuthRequired(): boolean {
  return process.env.OPERATOR_AUTH_REQUIRED === "true";
}

export function sessionCookieName(): string {
  return cookieName;
}

export function encodeSession(token: string): string {
  const secret = process.env.SESSION_SECRET;
  if (!secret || secret.length < 32) throw new Error("SESSION_SECRET is required");
  const payload = Buffer.from(JSON.stringify({ token, expires: Date.now() + lifetimeSeconds * 1000 })).toString("base64url");
  const signature = createHmac("sha256", secret).update(payload).digest("base64url");
  return `${payload}.${signature}`;
}

export function readSession(request: NextRequest): string | null {
  if (!operatorAuthRequired()) return null;
  const secret = process.env.SESSION_SECRET;
  if (!secret || secret.length < 32) return null;
  const value = request.cookies.get(cookieName)?.value;
  if (!value) return null;
  const [payload, supplied, extra] = value.split(".");
  if (!payload || !supplied || extra) return null;
  const expected = createHmac("sha256", secret).update(payload).digest();
  let signature: Buffer;
  try { signature = Buffer.from(supplied, "base64url"); } catch { return null; }
  if (signature.length !== expected.length || !timingSafeEqual(signature, expected)) return null;
  try {
    const decoded = JSON.parse(Buffer.from(payload, "base64url").toString());
    return typeof decoded.token === "string" && decoded.expires > Date.now() ? decoded.token : null;
  } catch { return null; }
}
