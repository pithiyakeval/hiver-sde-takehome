import { NextResponse } from "next/server";

export const runtime = "nodejs";

export async function GET() {
  try {
    const configured = process.env.API_BASE_URL || "http://127.0.0.1:8000";
    const base = /^https?:\/\//.test(configured) ? configured : `http://${configured}`;
    const response = await fetch(
      `${base.replace(/\/$/, "")}/api/v1/system/diagnostics`,
      {
        cache: "no-store",
        signal: AbortSignal.timeout(5000),
        headers: process.env.API_KEY
          ? { "X-API-Key": process.env.API_KEY }
          : {},
      },
    );
    if (!response.ok) throw new Error("Diagnostics unavailable");
    return NextResponse.json(await response.json(), {
      status: 200,
      headers: { "cache-control": "no-store" },
    });
  } catch {
    return NextResponse.json(
      {
        ready: false,
        database: "unavailable",
        retrieval_corpus: "unavailable",
        model: "unavailable",
        model_name: "unknown",
        model_latency_ms: null,
        mode: "live",
      },
      { status: 200, headers: { "cache-control": "no-store" } },
    );
  }
}
