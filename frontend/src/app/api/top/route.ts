import { NextResponse } from "next/server";

export async function GET(request: Request) {
  const { searchParams } = new URL(request.url);

  const region = searchParams.get("region") ?? "mercosur";
  const subdivision = searchParams.get("subdivision");
  const country = searchParams.get("country");
  const range = searchParams.get("range") ?? "24h";
  const q = searchParams.get("q") ?? "";
  const limit = searchParams.get("limit") ?? "30";

  const backend = process.env.BACKEND_URL || "http://127.0.0.1:8000";

  const backendParams = new URLSearchParams();
  backendParams.set("region", region);
  backendParams.set("range", range);
  backendParams.set("q", q);
  backendParams.set("limit", limit);

  if (subdivision) {
    backendParams.set("subdivision", subdivision);
  }

  if (country) {
    backendParams.set("country", country);
  }

  const sources = searchParams.get("sources");
  if (sources) {
    backendParams.set("sources", sources);
  }

  const url = `${backend}/top?${backendParams.toString()}`;

  try {
    const res = await fetch(url, { cache: "no-store" });
    const text = await res.text();

    let data: any;
    try {
      data = JSON.parse(text);
    } catch {
      data = { raw: text };
    }

    // Let Vercel's edge keep a good answer for 60s (and serve it while it fetches a
    // fresh one for up to 10 min). The headlines are the same for everyone asking the
    // same question, and without this every visit, including Google's page renderer,
    // waited on the backend; Google gave up on it ("Other error") and saw no headlines.
    const headers: Record<string, string> = res.ok
      ? { "Cache-Control": "public, s-maxage=60, stale-while-revalidate=600" }
      : { "Cache-Control": "no-store" };
    return NextResponse.json(data, { status: res.status, headers });
  } catch (e: any) {
    return NextResponse.json(
      {
        error: "Failed to reach backend from Next.js API route",
        backend_url_used: backend,
        backend_request_url: url,
        detail: String(e),
      },
      { status: 502 }
    );
  }
}