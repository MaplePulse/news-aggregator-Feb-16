/**
 * Server-side headline fetch for the region and country pages.
 *
 * These pages put real headlines in the HTML itself, so search engines see
 * them without running the app's JavaScript. Results are cached for 15 minutes
 * (Next.js data cache), so the slow first build of a region (10-30s on the
 * backend) is paid at most once per 15 minutes per page.
 */

export type Headline = {
  clusterId: string;
  title: string;
  summary: string;
  source: string;
  publishedUtc: string;
  sourcesCount: number;
  path: string;
};

type BackendCluster = {
  cluster_id: string;
  sources_count?: number;
  best_item?: {
    title?: string;
    title_en?: string | null;
    summary_en?: string | null;
    source?: string;
    published_utc?: string;
  };
};

export const HEADLINES_REVALIDATE_S = 900;
// Under the pages' 60s maxDuration. The fetch's own abort signal alone didn't stop
// the wait: region pages ran into Vercel's 60s timeout while the backend was busy.
const FETCH_TIMEOUT_MS = 25000;
// Ask the backend for the same page size as the homepage (30), because the
// backend's translator keeps those pages ready. Asking for 20 never matched them,
// so every region and country page was a full rebuild on the backend.
const BACKEND_PAGE_LIMIT = 30;

function withTimeout<T>(promise: Promise<T>, ms: number): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<never>((_, reject) => {
    timer = setTimeout(() => reject(new Error(`timed out after ${ms}ms`)), ms);
  });
  return Promise.race([promise, timeout]).finally(() => clearTimeout(timer));
}

/** Same slug rule as /api/sitemap-news, so both point at the same story address. */
export function storySlug(title: string): string {
  return title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 80);
}

export function storyPath(region: string, clusterId: string, title: string): string {
  return `/article/${encodeURIComponent(region)}/${encodeURIComponent(clusterId)}/${storySlug(title)}`;
}

/**
 * When the backend is down or busy this throws, rather than returning no
 * headlines: Next.js then keeps serving the page's last good copy and tries
 * again on a later visit. Returning [] used to cache an empty page for 15
 * minutes. During `next build` it still returns [] so a backend hiccup can't
 * fail a deploy.
 */
export async function fetchHeadlines(
  region: string,
  subdivision: string | null,
  limit = 20
): Promise<Headline[]> {
  const backend = process.env.BACKEND_URL || "http://127.0.0.1:8000";
  const params = new URLSearchParams({
    region,
    range: "24h",
    q: "",
    limit: String(Math.max(limit, BACKEND_PAGE_LIMIT)),
  });
  if (subdivision) params.set("subdivision", subdivision);

  let clusters: BackendCluster[];
  try {
    const res = await withTimeout(
      fetch(`${backend}/top?${params.toString()}`, {
        next: { revalidate: HEADLINES_REVALIDATE_S },
        signal: AbortSignal.timeout(FETCH_TIMEOUT_MS),
      }),
      FETCH_TIMEOUT_MS
    );
    if (!res.ok) throw new Error(`backend /top returned ${res.status}`);
    const data = await res.json();
    clusters = Array.isArray(data?.clusters) ? data.clusters : [];
  } catch (err) {
    if (process.env.NEXT_PHASE === "phase-production-build") return [];
    throw new Error(`Headlines for ${region}/${subdivision ?? "default"} unavailable: ${String(err)}`);
  }

  const out: Headline[] = [];
  for (const c of clusters) {
    const item = c.best_item;
    // Only translated stories: the page promises news in English.
    const title = item?.title_en?.trim();
    if (!c.cluster_id || !title) continue;
    out.push({
      clusterId: c.cluster_id,
      title,
      summary: item?.summary_en?.trim() || "",
      source: item?.source || "",
      publishedUtc: item?.published_utc || "",
      sourcesCount: c.sources_count || 1,
      path: storyPath(region, c.cluster_id, title),
    });
    if (out.length >= limit) break;
  }
  return out;
}
