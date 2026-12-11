/** Checking a server's address before a token is sent to it. */

export type UrlCheck =
  | { readonly ok: true; readonly url: string; readonly origin: string }
  | { readonly ok: false; readonly problem: string };

/** A server address the person typed: tidy it, or say what is wrong with it. Plain
 * http is allowed for this computer only, so a token is never sent in the clear
 * across a network. */
export function checkServerUrl(text: string): UrlCheck {
  const trimmed = text.trim();
  if (trimmed === "") return { ok: false, problem: "Enter the server's address." };
  let url: URL;
  try {
    url = new URL(trimmed);
  } catch {
    return { ok: false, problem: "That is not a web address. It should start with https://" };
  }
  const local = url.hostname === "localhost" || url.hostname === "127.0.0.1";
  if (url.protocol !== "https:" && !(url.protocol === "http:" && local)) {
    return {
      ok: false,
      problem: "The address must start with https:// (http:// only for localhost).",
    };
  }
  if (url.username !== "" || url.password !== "") {
    return { ok: false, problem: "The address must not contain a name or password." };
  }
  if (url.search !== "" || url.hash !== "") {
    return { ok: false, problem: "The address must not contain ? or #." };
  }
  const path = url.pathname.replace(/\/+$/, "");
  return { ok: true, url: `${url.origin}${path}`, origin: url.origin };
}
