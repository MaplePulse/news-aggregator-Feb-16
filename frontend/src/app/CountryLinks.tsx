import Link from "next/link";
import { REGIONS, countryPath } from "@/lib/regions";

/**
 * Plain links to every region and country page. Rendered on the server, so
 * search engines can find those pages from the homepage without running the app.
 */
export default function CountryLinks() {
  return (
    <nav aria-label="News in English by country" className="mt-8 text-left text-xs text-gray-500 dark:text-gray-500">
      <h2 className="mb-3 text-center text-sm font-semibold text-gray-600 dark:text-gray-400">
        News in English by country
      </h2>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {Object.values(REGIONS).map((r) => (
          <div key={r.key}>
            <Link
              href={`/regions/${r.key}`}
              className="font-semibold text-gray-600 hover:text-gray-900 dark:text-gray-400 dark:hover:text-gray-200"
            >
              {r.name}
            </Link>
            <ul className="mt-1 flex flex-wrap gap-x-3 gap-y-1">
              {r.countries.map((c) => (
                <li key={c.key}>
                  <Link href={countryPath(r.key, c.slug)} className="hover:text-gray-700 dark:hover:text-gray-300">
                    {c.name}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </nav>
  );
}
