import { NextResponse } from "next/server";

// Legacy preview endpoint: intentionally unavailable in the persistent MVP.
export async function GET() {
  return NextResponse.json({ error: "Not found" }, {
    status: 404, headers: { "Cache-Control": "no-store" },
  });
}
