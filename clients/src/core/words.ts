/** The sentences more than one page says when something goes wrong. */

/** Nothing came back: no network, the address is wrong, or the answer took too long. */
export const UNREACHABLE = "We can't connect. Check your internet, then try again.";

export const NEEDS_HTTPS =
  "This page only sends your access key over https. Open it at its https:// address.";

/** Our answer came but can't be read. */
export const BAD_ANSWER = "Something went wrong on our side. Reload the page.";

/** Any other error. The number stays: people send screenshots, and it is how we find it. */
export function errorText(status: number): string {
  return `Something went wrong on our side. Try again in a minute. (${status})`;
}

export const TOO_MANY = "Too many tries. Wait a minute, then try again.";

export const BUSY = "We're busy right now. Try again in a minute.";

/** A site's name as it writes it, from the word the server sends. */
export const sourceName = (source: string): string => (source === "rotowire" ? "RotoWire" : source);
