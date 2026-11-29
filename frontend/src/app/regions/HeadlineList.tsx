import Link from "next/link";
import type { Headline } from "@/lib/headlines";

function formatTime(iso: string): string {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleString("en-GB", {
      day: "numeric",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
      timeZone: "UTC",
      timeZoneName: "short",
    });
  } catch {
    return "";
  }
}

/** Server-rendered list of translated headlines, each linking to its story page. */
export default function HeadlineList({
  headlines,
  appHref,
  placeName,
}: {
  headlines: Headline[];
  appHref: string;
  placeName: string;
}) {
  if (headlines.length === 0) {
    return (
      <p className="mt-3 text-gray-600 dark:text-gray-400">
        Today&apos;s {placeName} headlines are still being gathered.{" "}
        <Link href={appHref} className="text-blue-600 hover:underline dark:text-blue-400">
          Open the live feed
        </Link>{" "}
        to see them as they arrive.
      </p>
    );
  }

  return (
    <ul className="mt-4 divide-y divide-gray-200 dark:divide-gray-800">
      {headlines.map((h) => (
        <li key={h.clusterId} className="py-4">
          <Link
            href={h.path}
            className="text-lg font-semibold leading-snug text-gray-950 hover:text-blue-600 dark:text-white dark:hover:text-blue-400"
          >
            {h.title}
          </Link>
          {h.summary ? (
            <p className="mt-1 text-sm leading-relaxed text-gray-600 dark:text-gray-400">{h.summary}</p>
          ) : null}
          <p className="mt-1 text-xs text-gray-500 dark:text-gray-500">
            {h.source}
            {h.sourcesCount > 1 ? ` + ${h.sourcesCount - 1} more` : ""}
            {h.publishedUtc ? <> · <time dateTime={h.publishedUtc}>{formatTime(h.publishedUtc)}</time></> : null}
          </p>
        </li>
      ))}
    </ul>
  );
}
