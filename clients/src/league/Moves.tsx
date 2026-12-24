/** The Trades and pickups, Season recap and Managers tabs: all read the graded moves of
 * the league chosen on the Waivers tab (Sleeper) or the ESPN league the extension sent. */
import type { JSX } from "preact";

import { GetExtension } from "../ui/GetExtension";
import { DraftVsReality } from "./DraftVsReality";
import {
  EXPIRED_VISIT,
  espnLeagueWasKnown,
  loadChoice,
  usernameFor,
  type Failure,
  type Platform,
} from "./load";
import { PROFILES_CSS } from "./profiles.styles";
import { RECAP_CSS } from "./recap.styles";
import { PicturesFrom } from "./pics";
import { Transactions } from "./Transactions";
import { TRADES_CSS } from "./trades.styles";
import type { LeagueTab, TabProps } from "./types";
import type { PanelProps } from "./Waivers";
import { Loading } from "./Loading";
import { NeedsKey } from "./NeedsKey";
import { useEspnChoice } from "./espn-choice";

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
  if (props.platform === "sleeper") return loadChoice(props.storage)?.leagueId ?? null;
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
      <div class="ots-status">
        <p class="otd-problem" role="alert">
          {leagueId.failure.message}
        </p>
        <button type="button" class="ot-btn" onClick={leagueId.retry}>
          Try again
        </button>
      </div>
    );
  }
  return (
    <p class="ots-status">
      {props.platform === "sleeper" ? (
        "Choose your league above."
      ) : props.storage !== undefined &&
        props.token !== undefined &&
        espnLeagueWasKnown(props.storage, props.token) ? (
        EXPIRED_VISIT
      ) : (
        <>
          No ESPN league yet: open your league on ESPN with the extension.
          <GetExtension />
        </>
      )}
    </p>
  );
}

/** The graded trades and pickups of the league chosen on the Waivers tab (Sleeper) or
 * the ESPN league the extension last sent. */
export function MovesPanel(
  props: PanelProps & {
    readonly platform: Platform;
    readonly as: "moves" | "managers" | "recap" | "whatif" | "draft" | "regret" | "luck";
  },
): JSX.Element {
  const { serverUrl, fetch, token, platform } = props;
  const leagueId = useChosenLeague(props);
  if (typeof leagueId !== "string") {
    return (
      <NoLeague
        leagueId={leagueId}
        platform={platform}
        storage={props.storage}
        token={props.token}
      />
    );
  }
  const username = platform === "sleeper" ? usernameFor(props.storage, leagueId) : undefined;
  const shared = { serverUrl, fetch, token, platform, leagueId, onKey: props.onKey, username };
  if (props.as === "draft") return <DraftVsReality {...shared} />;
  return (
    <PicturesFrom platform={platform}>
      <Transactions {...shared} as={props.as} />
    </PicturesFrom>
  );
}

export const movesTab: LeagueTab = {
  id: "moves",
  label: "Trades and pickups",
  panel: (props) => <MovesPanel {...props} as="moves" />,
  css: TRADES_CSS,
};

export const recapTab: LeagueTab = {
  id: "recap",
  label: "Season recap",
  panel: (props) => <MovesPanel {...props} as="recap" />,
  css: RECAP_CSS,
};

export const managersTab: LeagueTab = {
  id: "managers",
  label: "Managers",
  panel: (props) => <MovesPanel {...props} as="managers" />,
  css: PROFILES_CSS,
};
