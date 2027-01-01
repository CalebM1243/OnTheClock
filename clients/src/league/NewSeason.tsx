/** "Office has a new season": shown where last year's league would otherwise be all there
 * is. Used by the League page, the Draft page and the Prep pages' league row. */
import type { JSX } from "preact";

import type { TextStore } from "../dashboard/remembered";
import type { Renewal } from "./renewal";

/** Save this year's league as the choice, everywhere, then `then`. */
export function goToLeague(
  storage: TextStore,
  username: string,
  league: { readonly leagueId: string; readonly name: string },
  then: () => void,
): void {
  void import("../site/league-link").then((link) => {
    link.rememberSleeper(storage, {
      leagueId: league.leagueId,
      username,
      name: league.name,
    });
    link.rememberPlatform(storage, "sleeper");
    then();
  });
}

export function NewSeason(props: {
  readonly found: Renewal;
  /** The chosen (old) league's name. */
  readonly name: string | null;
  readonly onGo: (league: { readonly leagueId: string; readonly name: string }) => void;
  /** Another button on the page is already the next thing to do. */
  readonly plain?: boolean;
  /** Where the person picks from the list; none when the page has its own way. */
  readonly listHref?: string;
  /** The page is about this year's league already: one quiet line to make it the choice. */
  readonly line?: boolean;
}): JSX.Element {
  const { found, listHref } = props;
  if (found.kind === "look") {
    return (
      <div class="ots-new-season">
        <p>
          {props.name ?? "Your league"} may have a new season.{" "}
          {listHref === undefined ? (
            "Press Switch league to find it."
          ) : (
            <>
              Find it on the <a href={listHref}>League page</a> under Switch league.
            </>
          )}
        </p>
      </div>
    );
  }
  const { league, sure } = found;
  if (props.line === true) {
    return (
      <p class="ots-new-season-line">
        <button type="button" class="ot-btn" data-kind="quiet" onClick={() => props.onGo(league)}>
          Go to this year's league
        </button>
      </p>
    );
  }
  return (
    <div class="ots-new-season">
      <p>
        <strong>
          {sure ? `${league.name} has a new season` : `Is this your league? ${league.name}`}
          {sure || !league.season ? "" : ` · ${league.season}`}
        </strong>
      </p>
      <button
        type="button"
        class="ot-btn"
        data-kind={props.plain === true ? undefined : "primary"}
        onClick={() => props.onGo(league)}
      >
        {sure ? "Go to this year's league" : "Go to this league"}
      </button>
    </div>
  );
}
