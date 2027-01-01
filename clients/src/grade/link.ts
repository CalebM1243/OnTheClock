/** What someone pasted into the grade box. Only the digits leave the box, and only a
 * Sleeper address is read for them. */
export type Asked =
  | { readonly kind: "draft" | "league" | "any"; readonly id: string }
  | { readonly kind: "espn" }
  | { readonly kind: "no" };

const SLEEPER = /^(?:www\.)?sleeper\.(?:com|app)$/;
const ESPN = /(?:^|\.)espn\.com$/;
const DIGITS = /^\d{1,25}$/;

/** The id a Sleeper path names: `/draft/nfl/<id>` or `/leagues/<id>/…`. */
function fromPath(path: string): Asked {
  const [first, second, third] = path.split("/").filter(Boolean);
  if (first === "draft" && second === "nfl" && third !== undefined && DIGITS.test(third))
    return { kind: "draft", id: third };
  if (first === "leagues" && second !== undefined && DIGITS.test(second))
    return { kind: "league", id: second };
  return { kind: "no" };
}

export function asked(pasted: string): Asked {
  const text = pasted.trim();
  if (DIGITS.test(text)) return { kind: "any", id: text };
  let url: URL;
  try {
    url = new URL(/^[a-z]+:\/\//i.test(text) ? text : `https://${text}`);
  } catch {
    return { kind: "no" };
  }
  const host = url.hostname.toLowerCase();
  if (ESPN.test(host)) return { kind: "espn" };
  return SLEEPER.test(host) ? fromPath(url.pathname) : { kind: "no" };
}
