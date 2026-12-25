/** The sentences shown when something didn't load: ours, never the server's own trouble. */
import { UNREACHABLE } from "../core/words";

export const OUR_SIDE = "Something went wrong on our side. Try again in a minute.";
export const NO_CONNECTION = UNREACHABLE;

/** Words that show the text was not written for the person reading it. */
const INTERNAL = /internal server error|traceback|\.json\b|\.py\b|[\\/][\w.-]+[\\/]/i;

/** The sentence the server wrote for a refusal it chose to make ("your account was kept"),
 * or null where its text is not for people: it broke (500, 502, 504), or names its files. */
export function readableDetail(status: number, detail: unknown): string | null {
  if (status === 500 || status === 502 || status === 504) return null;
  if (typeof detail !== "string" || detail === "" || detail.length > 300) return null;
  return INTERNAL.test(detail) ? null : detail;
}
