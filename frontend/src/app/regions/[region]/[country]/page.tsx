import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { REGIONS, SITE_URL, countryPath, findCountry } from "@/lib/regions";
import { fetchHeadlines } from "@/lib/headlines";
import HeadlineList from "../../HeadlineList";
import FollowLinks from "../../FollowLinks";

// Rebuild with fresh headlines every 15 minutes.
export const revalidate = 900;
// Headlines can take 10-30s to build on the backend when nothing is cached.
export const maxDuration = 60;
// Not pre-built at deploy time (that would call the backend ~33 times during
// the build). Each page is built on its first visit, then cached as above.
export const dynamicParams = true;
export function generateStaticParams() {
  return [];
}

type PageProps = {
  params: Promise<{ region: string; country: string }>;
};

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { region, country } = await params;
  const info = REGIONS[region];
  const place = findCountry(region, country);
  if (!info || !place) return { title: "Page not found | Regional Pulse News" };

  const title = `${place.name} News in English Today | Regional Pulse News`;
  const description = `Today's ${place.name} news in English: the latest headlines from ${place.name}'s own newspapers, translated into English and updated through the day. Free, no account needed.`;
  const url = `${SITE_URL}${countryPath(region, place.slug)}`;

  return {
    title,
    description,
    openGraph: { title, description, url, siteName: "Regional Pulse News", type: "website" },
    alternates: { canonical: url },
  };
}

export default async function CountryPage({ params }: PageProps) {
  const { region, country } = await params;
  const info = REGIONS[region];
  const place = findCountry(region, country);
  if (!info || !place) notFound();

  const headlines = await fetchHeadlines(region, place.key, 20);
  const sources = [...new Set(headlines.map((h) => h.source).filter(Boolean))];
  const appHref = `/?region=${encodeURIComponent(region)}&country=${encodeURIComponent(place.key)}`;
  const others = info.countries.filter((c) => c.key !== place.key);

  const breadcrumbJsonLd = {
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    itemListElement: [
      { "@type": "ListItem", position: 1, name: "Regional Pulse News", item: SITE_URL },
      { "@type": "ListItem", position: 2, name: `${info.name} news`, item: `${SITE_URL}/regions/${region}` },
      {
        "@type": "ListItem",
        position: 3,
        name: `${place.name} news`,
        item: `${SITE_URL}${countryPath(region, place.slug)}`,
      },
    ],
  };

  return (
    <>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumbJsonLd) }}
      />

      <main className="mx-auto max-w-3xl px-5 py-10 sm:px-8 sm:py-16">
        <nav className="mb-8 flex flex-wrap items-center gap-2 text-sm text-blue-600 dark:text-blue-400">
          <Link href="/" className="hover:underline">
            Home
          </Link>
          <span className="text-gray-400">/</span>
          <Link href={`/regions/${region}`} className="hover:underline">
            {info.name}
          </Link>
        </nav>

        <h1 className="text-4xl font-extrabold tracking-tight text-gray-950 dark:text-white sm:text-5xl">
          {place.name} <span className="text-blue-500">News in English</span>
        </h1>

        <p className="mt-4 text-lg leading-relaxed text-gray-600 dark:text-gray-400">
          Today&apos;s news from {place.name}, translated into English from{" "}
          {sources.length > 0 ? (
            <>
              local outlets including <strong>{sources.slice(0, 4).join(", ")}</strong>
            </>
          ) : (
            <>{place.name}&apos;s own newspapers</>
          )}
          . Every story links to the original publisher.
        </p>

        <section className="mt-8">
          <h2 className="text-2xl font-bold text-gray-900 dark:text-white">
            Latest {place.name} headlines
          </h2>
          <HeadlineList headlines={headlines} appHref={appHref} placeName={place.name} />
        </section>

        <div className="mt-8 flex flex-wrap gap-3">
          <Link
            href={appHref}
            className="inline-flex items-center gap-2 rounded-full bg-blue-600 px-6 py-3 text-sm font-semibold text-white transition hover:bg-blue-700"
          >
            Open the live {place.name} feed →
          </Link>
        </div>

        <section className="mt-10">
          <h2 className="text-2xl font-bold text-gray-900 dark:text-white">How it works</h2>
          <p className="mt-2 text-gray-600 dark:text-gray-400">
            Regional Pulse News reads the public news feeds of established {place.name} outlets
            through the day. Headlines and short summaries are translated into English by AI, and
            stories covered by several outlets are grouped together. We don&apos;t rewrite or
            comment on the news: for the full article, follow the link to the original source.
          </p>
        </section>

        <section className="mt-10">
          <h2 className="text-lg font-semibold text-gray-900 dark:text-white">
            More {info.name} news in English
          </h2>
          <ul className="mt-3 flex flex-wrap gap-2">
            {others.map((c) => (
              <li key={c.key}>
                <Link
                  href={countryPath(region, c.slug)}
                  className="inline-block rounded-full border border-gray-300 px-3 py-1 text-sm text-gray-700 hover:border-blue-400 hover:text-blue-700 dark:border-gray-700 dark:text-gray-300 dark:hover:text-blue-300"
                >
                  {c.name}
                </Link>
              </li>
            ))}
          </ul>
        </section>

        <FollowLinks />
      </main>
    </>
  );
}
