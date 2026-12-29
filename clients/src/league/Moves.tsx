/** Which league a tab reads, and what it shows while there is none. Every tab uses this,
 * so it stays in the League page's first load (the More pages load later: more-pages.ts). */
import { Problem } from "../site/Problem";
import type { JSX } from "preact";

import { GetExtension, useHasExtension } from "../ui/GetExtension";
import {
  chosenLeague,
  EXPIRED_VISIT,
  espnLeagueWasKnown,
  type Failure,
  type Platform,
} from "./load";
import type { TabProps } from "./types";
import { Loading } from "./Loading";
import { NeedsKey } from "./NeedsKey";
import { Stale } from "./Stale";
import { chosenEspnLeague, useEspnChoice } from "./espn-choice";

/** What a tab is told about its league: an id; `undefined` while ESPN leagues load; `null`
 * for none; or the failed read of the ESPN league list, with the way to try it again. */
export interface LeagueTrouble {
  readonly failure: Failure;
  readonly retry: () => void;
}
export type ChosenLeague = string | null | undefined | LeagueTrouble;

/** The league the tabs read: the one chosen on the Waivers tab (Sleeper) or the ESPN
 * league the extension last sent (or this browser chose, when the list can't be read). */
export function useChosenLeague(props: TabProps): ChosenLeague {
  const espn = useEspnChoice(props);
  if (props.platform !== "espn") {
    return chosenLeague(props.storage, props.platform)?.leagueId ?? null;
  }
  switch (espn.kind) {
    case "looking":
      return undefined;
    case "none":
      return null;
    case "league":
      return espn.leagueId;
    default:
      return { failure: espn.failure, retry: espn.retry };
  }
}

function NoEspnYet(): JSX.Element {
  const has = useHasExtension();
  return (
    <>
      {has
        ? "No ESPN league yet."
        : "No ESPN league yet: open your league on ESPN with the extension."}{" "}
      Or <a href="/app/sample/">walk through a sample league</a>.
      <GetExtension />
    </>
  );
}

/** What a tab shows while there is no league to read yet. */
export function NoLeague(props: {
  readonly leagueId: Exclude<ChosenLeague, string>;
  readonly platform: Platform;
  readonly storage?: { getItem(key: string): string | null };
  readonly token?: string;
}): JSX.Element {
  const { leagueId } = props;
  if (leagueId === undefined) {
    return <Loading>Looking for your ESPN leagues…</Loading>;
  }
  if (leagueId !== null) {
    if (leagueId.failure.kind === "needs-key") {
      return <NeedsKey wrongKey={leagueId.failure.wrongKey} />;
    }
    return (
      <Problem
        page
        what="your league"
        message={leagueId.failure.message}
        onRetry={leagueId.retry}
      />
    );
  }
  if (
    props.platform === "espn" &&
    props.storage !== undefined &&
    props.token !== undefined &&
    espnLeagueWasKnown(props.storage, props.token)
  ) {
    return <Stale message={EXPIRED_VISIT} leagueId={chosenEspnLeague(props.storage)} />;
  }
  return (
    <p class="ots-status">
      {props.platform === "sleeper" ? (
        "Choose your league above."
      ) : (
        <>
          <NoEspnYet />
        </>
      )}
    </p>
  );
}
