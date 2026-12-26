/** Where a press on "Connect Yahoo" outside the account page leads (ConnectYahoo.tsx). */
import { startYahoo } from "../account/load";
import { loadRemembered } from "../dashboard/remembered";
import { browserStore } from "./browser-store";
import { YAHOO_CONNECT_PAGE } from "./problem-words";

/** Yahoo's own page, or the account page where the sign-in couldn't be started. From the
 * League page a yes at Yahoo leads back there. */
export async function yahooAddress(): Promise<string> {
  const { token } = loadRemembered(browserStore());
  const back = location.pathname.startsWith("/app/league/") ? "league" : "account";
  const got = await startYahoo((url, init) => fetch(url, init), location.origin, token, back);
  return got.kind === "go" ? got.url : YAHOO_CONNECT_PAGE;
}
