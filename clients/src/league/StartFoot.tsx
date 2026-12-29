/**
 * The last line of the start page's card: what to do meanwhile. Someone looking at the ESPN
 * steps for the first time has a league, so they are told what works without the extension.
 */
import type { JSX } from "preact";

export function NoLeagueYet(): JSX.Element {
  return (
    <p class="otl-start-none">
      No league yet? <a href="/app/practice/">Try a practice draft</a> or{" "}
      <a href="/app/sample/">walk through a sample league</a>
    </p>
  );
}

export function NotNow(): JSX.Element {
  return (
    <div class="otl-start-none">
      <p>
        <strong>Not now?</strong> These work without it, once you set your league's size and
        scoring:
      </p>
      <p class="otl-start-without">
        <a href="/app/practice/">Practice draft</a>
        <a href="/app/board/">Player tiers</a>
        <a href="/app/cheatsheet/">Cheat sheet</a>
      </p>
      <p>
        Or <a href="/app/sample/">walk through a sample league</a>
      </p>
    </div>
  );
}
