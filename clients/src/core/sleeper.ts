/** Finding a Sleeper draft's id in what a page or a person gives us. */
import { DRAFT_ID } from "./channel";

/** The draft a Sleeper page shows, from its address; null on any other page. */
export function draftIdFromUrl(href: string): string | null {
  let url: URL;
  try {
    url = new URL(href);
  } catch {
    return null;
  }
  if (url.hostname !== "sleeper.com" && url.hostname !== "sleeper.app") return null;
  const match = /^\/draft\/nfl\/(\d{1,25})(?:\/|$)/.exec(url.pathname);
  return match?.[1] ?? null;
}

/** What a person typed or pasted: a draft's link, or just its number. */
export function draftIdFromInput(text: string): string | null {
  const trimmed = text.trim();
  if (DRAFT_ID.test(trimmed)) return trimmed;
  return draftIdFromUrl(trimmed) ?? draftIdFromUrl(`https://${trimmed}`);
}
