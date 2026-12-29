/**
 * Each team's chance of making the playoffs on Standings (issue #2955). The numbers are the
 * last ones in the playoff-odds answer, the one Playoff odds draws, rounded by the same
 * function, so the two pages can't disagree. Read after the standings are up; no answer
 * means no chances and no word about it.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { PlayoffOdds } from "../core/api.gen";
import { chanceWords, percent } from "./oddsChart";
import { loadPlayoffOdds } from "./oddsLoad";
import type { RosterAsking } from "./TeamRoster";

export interface Chances {
  /** The week the numbers are after: the last finished one, never this week's scores. */
  readonly week: number;
  readonly of: ReadonlyMap<number, number>;
}

/** `"wait"` while the answer is on its way (its room is held), `null` when there are none. */
export type StandingChances = Chances | "wait" | null;

/** The chances in an odds answer; `null` once the playoffs are on or the season is over. */
export function chancesFrom(odds: PlayoffOdds): Chances | null {
  const week = odds.weeks.at(-1);
  if (odds.bracket || !odds.inSeason || week === undefined) return null;
  const of = new Map<number, number>();
  for (const team of odds.teams) {
    const now = team.playoffs.at(-1);
    if (now !== undefined) of.set(team.team, now);
  }
  return { week, of };
}

/** Asked once for a league, when `wanted`: a regular season with a finished week. */
export function useStandingChances(asking: RosterAsking, wanted: boolean): StandingChances {
  const { fetch, serverUrl, token, platform, leagueId, username } = asking;
  const [read, setRead] = useState<{ league: string; chances: Chances | null } | null>(null);
  const league = [serverUrl, token, platform, leagueId, username ?? ""].join("\u0000");
  useEffect(() => {
    if (!wanted) return undefined;
    let live = true;
    const who = { platform, leagueId, username: username ?? "" };
    void loadPlayoffOdds(fetch, serverUrl, token, who).then((got) => {
      if (live) setRead({ league, chances: got.kind === "ok" ? chancesFrom(got.odds) : null });
    });
    return () => {
      live = false;
    };
  }, [fetch, league, wanted]);
  if (!wanted) return null;
  return read?.league === league ? read.chances : "wait";
}

/** One team's chance, which opens Playoff odds. An empty one holds its place. */
export function ChanceTap(props: {
  readonly chance: number | undefined;
  /** What follows the figure, where no heading names it. */
  readonly after?: string;
  readonly onOdds: (() => void) | undefined;
}): JSX.Element {
  const { chance, after = "", onOdds } = props;
  if (chance === undefined) return <span class="otl-stand-chance" aria-hidden="true" />;
  const figure = `${percent(chance)}${after}`;
  // It starts with what is seen, so asking for those words by voice finds it.
  const name = after === "" ? `${figure} chance of the playoffs` : `${figure} chance`;
  if (!onOdds) {
    return (
      <span class="otl-stand-chance">
        <span aria-hidden="true">{figure}</span>
        <span class="otl-sr">{name}, </span>
      </span>
    );
  }
  return (
    <button type="button" class="otl-stand-chance" aria-label={name} onClick={onOdds}>
      {figure}
    </button>
  );
}

/** The line on your own card: "78% to make the playoffs". */
export function OwnChanceLine(props: {
  readonly chances: StandingChances;
  readonly team: number;
  /** In "If scores hold", which this number does not follow. */
  readonly held: boolean;
  readonly onOdds: (() => void) | undefined;
}): JSX.Element | null {
  const { chances, onOdds } = props;
  if (chances === null) return null;
  const chance = chances === "wait" ? undefined : chances.of.get(props.team);
  if (chances === "wait" || chance === undefined) {
    return <p class="otl-stand-mychance" aria-hidden="true" />;
  }
  const after = props.held ? `, after week ${chances.week}` : "";
  const words = `${chanceWords(chance, false)} to make the playoffs${after}`;
  return (
    <p class="otl-stand-mychance">
      {onOdds ? (
        <button type="button" class="otl-ended-link" onClick={onOdds}>
          {words}
        </button>
      ) : (
        words
      )}
    </p>
  );
}
