import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  images: {
    remotePatterns: [
      {
        protocol: "https",
        hostname: "**", // allow all https sources (fine for this app)
      },
    ],
  },
  async headers() {
    return [
      {
        // Crawlers may load some /api/ feeds to render pages (see robots.ts),
        // but the raw data shouldn't appear in search results.
        source: "/api/:path*",
        headers: [{ key: "X-Robots-Tag", value: "noindex" }],
      },
      {
        // Proves to Bluesky that @regionalpulsenews.com is RPN's account.
        source: "/.well-known/atproto-did",
        headers: [{ key: "Content-Type", value: "text/plain; charset=utf-8" }],
      },
    ];
  },
  async redirects() {
    return [
      {
        source: "/mercosur",
        destination: "/?region=mercosur",
        permanent: true,
      },
    ];
  },
};

export default nextConfig;
