/**
 * What a draft's id looks like. Its own file, with no imports, so the pages that only
 * need to recognise an id do not download the live-draft connection code
 * (`channel.ts`, `messages.ts`) along with it.
 */

/** A Sleeper draft's number. */
export const DRAFT_ID = /^\d{1,25}$/;

/** A followed ESPN draft on our server (the extension in the draft room started it). */
export const ESPN_FEED_ID = /^espn-[0-9a-f]{32}$/;
export const YAHOO_FEED_ID = /^yahoo-[0-9a-f]{32}$/;

/** A practice draft on our server (the practice page started it). */
export const PRACTICE_ID = /^practice-[0-9a-f]{32}$/;
