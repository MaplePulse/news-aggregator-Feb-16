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

// AI training crawlers are kept off the whole site. In December 2026 they were a
// large share of the site's traffic (ClaudeBot alone made ~600 requests in 12
// hours, mostly to different articles), and each new article they open has to be
// built on the server, which used up Vercel's free allowance and overloaded the
// backend on Render. They send no readers. Search engines (Googlebot, Bingbot)
// and AI search tools that link back to the site (OAI-SearchBot, ChatGPT-User,
// PerplexityBot) are not in this list and stay allowed. Link previews
// (facebookexternalhit, Twitterbot) are unaffected.
const BLOCKED_AI_CRAWLERS = [
  "ClaudeBot",
  "anthropic-ai",
  "Amazonbot",
  "meta-externalagent",
  "Meta-WebIndexer",
  "GPTBot",
  "CCBot",
  "Bytespider",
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
      {
        userAgent: BLOCKED_AI_CRAWLERS,
        disallow: ["/"],
      },
    ],
    sitemap: [
      "https://regionalpulsenews.com/sitemap.xml",
      "https://regionalpulsenews.com/api/sitemap-news",
    ],
  };
}
