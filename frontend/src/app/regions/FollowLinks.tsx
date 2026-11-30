import { SOCIAL_LINKS } from "@/lib/social";

/** "Follow us" line for the region and country pages. */
export default function FollowLinks() {
  return (
    <p className="mt-10 text-sm text-gray-600 dark:text-gray-400">
      Get a translated headline every few hours: follow Regional Pulse News on{" "}
      {SOCIAL_LINKS.map((s, i) => (
        <span key={s.name}>
          {i > 0 ? " or " : null}
          <a
            href={s.href}
            target="_blank"
            rel="noopener"
            className="font-medium text-blue-600 hover:underline dark:text-blue-400"
          >
            {s.name}
          </a>
        </span>
      ))}
      .
    </p>
  );
}
