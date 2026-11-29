import type { MetadataRoute } from "next";
import { REGIONS, SITE_URL, countryPath } from "@/lib/regions";

// The "/?region=..." addresses used to be listed here, but they show the same
// page as the homepage, so Google reported them as empty duplicates. The region
// and country pages below carry real headlines in their HTML instead.
export default function sitemap(): MetadataRoute.Sitemap {
  const now = new Date().toISOString();
  const entries: MetadataRoute.Sitemap = [
    { url: SITE_URL, lastModified: now, changeFrequency: "hourly", priority: 1.0 },
  ];

  for (const region of Object.values(REGIONS)) {
    entries.push({
      url: `${SITE_URL}/regions/${region.key}`,
      lastModified: now,
      changeFrequency: "hourly",
      priority: 0.9,
    });
    for (const c of region.countries) {
      entries.push({
        url: `${SITE_URL}${countryPath(region.key, c.slug)}`,
        lastModified: now,
        changeFrequency: "hourly",
        priority: 0.8,
      });
    }
  }

  entries.push(
    { url: `${SITE_URL}/about`, lastModified: "2026-03-24", changeFrequency: "monthly", priority: 0.5 },
    { url: `${SITE_URL}/privacy`, lastModified: "2026-03-24", changeFrequency: "yearly", priority: 0.2 }
  );
  return entries;
}
