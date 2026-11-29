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
const FETCH_TIMEOUT_MS = 30000;

/** Same slug rule as /api/sitemap-news, so both point at the same story address. */
export function storySlug(title: string): string {
  return title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 80);
}

export function storyPath(region: string, clusterId: string, title: string): string {
  return `/article/${encodeURIComponent(region)}/${encodeURIComponent(clusterId)}/${storySlug(title)}`;
}

export async function fetchHeadlines(
  region: string,
  subdivision: string | null,
  limit = 20
): Promise<Headline[]> {
  const backend = process.env.BACKEND_URL || "http://127.0.0.1:8000";
  const params = new URLSearchParams({ region, range: "24h", q: "", limit: String(limit) });
  if (subdivision) params.set("subdivision", subdivision);

  try {
    const res = await fetch(`${backend}/top?${params.toString()}`, {
      next: { revalidate: HEADLINES_REVALIDATE_S },
      signal: AbortSignal.timeout(FETCH_TIMEOUT_MS),
    });
    if (!res.ok) return [];
    const data = await res.json();
    const clusters: BackendCluster[] = Array.isArray(data?.clusters) ? data.clusters : [];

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
    }
    return out;
  } catch {
    return [];
  }
}
