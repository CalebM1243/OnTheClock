/**
 * The one small cookie that carries the chosen league into an iPhone's home-screen app
 * (issue #1191). iOS copies a site's cookies, never its `localStorage`, when the app is
 * added. It holds a league (and a Sleeper username), never the access key or a sign-in.
 * Writing and reading it: ../league/iphone-carry.ts. Its own module so that signing out
 * can drop it without loading the League page.
 */

export const CARRY_COOKIE = "otc_carry";

/** Sent with the League page's requests only. */
export const CARRY_ATTRIBUTES = "Path=/app/league/; Secure; SameSite=Strict";

/** The part of `document` a cookie goes through. */
export interface CookieJar {
  cookie: string;
}

export function dropCarry(jar: CookieJar): void {
  jar.cookie = `${CARRY_COOKIE}=; ${CARRY_ATTRIBUTES}; Max-Age=0`;
}
