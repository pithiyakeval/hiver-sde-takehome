import { NextRequest, NextResponse } from "next/server";
import { operatorAuthRequired, readSession } from "../../../lib/operator-session";
import { randomUUID } from "node:crypto";

export const runtime = "nodejs";

const allowed =
  /^support\/(overview|activity|analyze|progress\/[A-Za-z0-9_-]{8,128}|cases(?:\/[A-Za-z0-9_-]+(?:\/(?:events|messages|turns|reply|approve|reject|escalate|resolve|draft|copilot))?)?)$/;
const runsAgent = /^support\/(analyze|cases\/[A-Za-z0-9_-]+\/(?:turns|copilot))$/;

async function proxy(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
) {
  const { path } = await context.params;
  const route = path.join("/");
  const requestId = request.headers.get("X-Request-ID") || randomUUID();
  if (!allowed.test(route))
    return failure("NOT_FOUND", "Unknown endpoint.", 404, false, requestId);
  const token = readSession(request);
  if (operatorAuthRequired() && !token)
    return failure("SIGN_IN_REQUIRED", "Your session has ended. Sign in again to continue.", 401, false, requestId);
  const configured = process.env.API_BASE_URL || "http://127.0.0.1:8000";
  const base = /^https?:\/\//.test(configured) ? configured : `http://${configured}`;
  const headers: Record<string, string> = { Accept: "application/json" };
  headers["X-Request-ID"] = requestId;
  if (process.env.API_KEY) headers["X-API-Key"] = process.env.API_KEY;
  if (token) headers.Authorization = `Bearer ${token}`;
  if (request.method === "POST" || request.method === "PATCH") headers["Content-Type"] = "application/json";
  const idempotencyKey = request.headers.get("Idempotency-Key");
  if (idempotencyKey && runsAgent.test(route)) headers["Idempotency-Key"] = idempotencyKey;
  try {
    const limit = AbortSignal.timeout(runsAgent.test(route) ? 180_000 : 20_000);
    const upstream = await fetch(`${base.replace(/\/$/, "")}/api/v1/${route}${request.nextUrl.search}`, {
      method: request.method,
      headers,
      body: request.method === "POST" || request.method === "PATCH" ? await request.text() : undefined,
      cache: "no-store",
      signal: AbortSignal.any([limit, request.signal]),
    });
    const retryAfter = upstream.headers.get("retry-after");
    return new NextResponse(await upstream.text(), {
      status: upstream.status,
      headers: {
        "content-type":
          upstream.headers.get("content-type") || "application/json",
        "cache-control": "no-store",
        "x-request-id": upstream.headers.get("x-request-id") || requestId,
        ...(retryAfter ? { "retry-after": retryAfter } : {}),
      },
    });
  } catch (cause) {
    if ((cause as Error)?.name === "TimeoutError")
      return failure("BACKEND_TIMEOUT", "The support service is taking too long. It may still finish, so trying again is safe and won't create a duplicate.", 504, true, requestId);
    return failure("BACKEND_UNAVAILABLE", "The support service isn't responding. Nothing was sent to a customer. Try again when it is running.", 503, true, requestId);
  }
}

function failure(code: string, message: string, status: number, retryable: boolean, requestId: string) {
  return NextResponse.json({ error: { code, message, retryable }, request_id: requestId }, { status, headers: { "x-request-id": requestId, "cache-control": "no-store" } });
}

export const GET = proxy;
export const POST = proxy;
export const PATCH = proxy;
