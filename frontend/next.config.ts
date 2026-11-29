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
