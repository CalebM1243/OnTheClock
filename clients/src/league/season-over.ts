/**
 * A finished league's pages (issue #961). The server answers Lineup, Waivers and Trades of
 * a league whose season ended with a 409 whose `detail` is a plain sentence ("This
 * league's season ended after week 17. The look-back tabs still work."). The pages show
 * that sentence as a normal notice instead of a text of their own. Every other 409 keeps
 * the page's own text.
 *
 * The start of the sentence is `season_over_text` in
 * `backend/src/ontheclock/waivers/season_end.py`; a backend test pins it.
 */
import type { Answer } from "./load";

export const SEASON_OVER_START = "This league's season ended after week";
const MAX_LENGTH = 200;

/** The server's season-over sentence in a 409's JSON, or `null` for any other answer. */
export function seasonOverSentence(json: unknown): string | null {
  const detail = (json as { detail?: unknown } | null)?.detail;
  if (typeof detail !== "string" || !detail.startsWith(SEASON_OVER_START)) return null;
  // Plain text only, and never more than a short sentence or two.
  let clean = "";
  for (let i = 0; i < detail.length; i++) {
    const code = detail.charCodeAt(i);
    clean += code < 32 || code === 127 ? " " : detail.charAt(i);
  }
  clean = clean.trim();
  return clean.length > MAX_LENGTH ? `${clean.slice(0, MAX_LENGTH - 1)}…` : clean;
}

/** The sentence of a 409 answer; `null` if it is some other 409 or can't be read. */
export async function seasonOverOf(answer: Answer): Promise<string | null> {
  if (answer.status !== 409) return null;
  try {
    return seasonOverSentence(await answer.json());
  } catch {
    return null;
  }
}
