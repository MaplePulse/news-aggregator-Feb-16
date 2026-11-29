import type { MetadataRoute } from "next";

// /api/ is off limits to crawlers, except (the more specific rule wins):
// - the Google News sitemap, so Google can read the sitemap we point it to below;
// - the read-only headline feeds the homepage loads. When these were blocked,
//   Google's renderer couldn't load any headlines, saw an empty page and
//   reported the homepage as a "Soft 404". (next.config.ts marks every /api/
//   response noindex, so the feeds themselves don't show up in search.)
// /api/enrich stays blocked, so crawlers never trigger paid translations.
const ALLOWED_API_PATHS = [
  "/api/sitemap-news",
  "/api/top",
  "/api/subdivisions",
  "/api/countries",
  "/api/sources",
];

export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      {
        userAgent: "*",
        allow: ["/", ...ALLOWED_API_PATHS],
        disallow: ["/api/"],
      },
      {
        userAgent: "Googlebot-News",
        allow: ["/", ...ALLOWED_API_PATHS],
        disallow: ["/api/"],
      },
    ],
    sitemap: [
      "https://regionalpulsenews.com/sitemap.xml",
      "https://regionalpulsenews.com/api/sitemap-news",
    ],
  };
}
