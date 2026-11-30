/**
 * RPN's own social accounts. The backend posts a translated story to each one
 * every few hours (see backend/main.py, "Social auto-posting").
 *
 * The Bluesky link uses the account's permanent id (DID), so it keeps working
 * if the handle changes (for example to @regionalpulsenews.com).
 */
export const BLUESKY_DID = "did:plc:3j6ogr7ffro27ji4n5uzwaji";

export const SOCIAL_LINKS = [
  { name: "Bluesky", href: `https://bsky.app/profile/${BLUESKY_DID}` },
  { name: "Telegram", href: "https://t.me/regionalpulsenews" },
] as const;
