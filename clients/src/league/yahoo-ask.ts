/**
 * Whether "Your leagues" asks Yahoo for the person's leagues (issue #1466). Yahoo is behind
 * a switch on the server: while it is off for someone, nothing is asked about it and the
 * list is what it always was. Apart from all-leagues.ts, which has no browser globals.
 */
import type { TextStore } from "../dashboard/remembered";
import { knownProbe } from "../site/account-probe";
import type { YahooAsk } from "./all-leagues";
import { loadYahooChoice } from "./load";

/** "used" where this browser has had a Yahoo league, "on" where the server has said that the
 * signed in person may use Yahoo, else "off". It asks the server nothing itself. */
export function yahooAsk(storage: TextStore, on = knownProbe()?.yahoo === true): YahooAsk {
  if (loadYahooChoice(storage) !== null) return "used";
  return on ? "on" : "off";
}
