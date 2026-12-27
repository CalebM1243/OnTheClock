/**
 * One team's players, under its row on Standings: who it has, best first by the points we
 * expect from each over the rest of the season, each opening his own view. The league's
 * rosters are read once, when the first team is opened (the answer the Trades page uses).
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { TradePlayerOut, TradeTeamOut } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { ProblemRow } from "../site/Problem";
import { PlayerMeta } from "../ui/PlayerMeta";
import type { LeagueFetch, Platform } from "./load";
import { loadTradeLeague, type LoadedTradeLeague } from "./trade-load";

/** What it takes to ask for the league's rosters. */
export interface RosterAsking {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  /** A Sleeper username; the other sites know who is asking. */
  readonly username?: string | null | undefined;
}

export interface Rosters {
  /** `undefined` until asked for, `null` while the answer is on its way. */
  readonly loaded: LoadedTradeLeague | null | undefined;
  /** Asks, once; again after a failure. */
  readonly ask: () => void;
}

/** The league's rosters, asked for when a team is first opened. */
export function useRosters(asking: RosterAsking | undefined): Rosters {
  const [loaded, setLoaded] = useState<LoadedTradeLeague | null | undefined>(undefined);
  const live = useRef(true);
  useEffect(() => () => void (live.current = false), []);
  // Another league starts over.
  useEffect(() => setLoaded(undefined), [asking?.platform, asking?.leagueId]);
  const ask = (): void => {
    if (asking === undefined || loaded === null || loaded?.kind === "ok") return;
    setLoaded(null);
    const { fetch, serverUrl, token, platform, leagueId } = asking;
    void loadTradeLeague(fetch, serverUrl, token, platform, leagueId, asking.username ?? null).then(
      (got) => {
        if (live.current) setLoaded(got);
      },
    );
  };
  return { loaded, ask };
}

/** His players, best first; those we don't rate after the rest, by name. */
export function rosterOrder(team: TradeTeamOut): TradePlayerOut[] {
  return [...team.players].sort(
    (a, b) =>
      Number(a.unrated === true) - Number(b.unrated === true) ||
      b.rosPoints - a.rosPoints ||
      a.name.localeCompare(b.name),
  );
}

export function TeamRoster(props: {
  /** The team's number, as the standings count it. */
  readonly team: number;
  readonly name: string;
  readonly rosters: Rosters;
}): JSX.Element {
  const { loaded, ask } = props.rosters;
  if (loaded === undefined || loaded === null)
    return (
      <p class="otl-stand-wait" role="status">
        Reading {props.name}'s players…
      </p>
    );
  if (loaded.kind !== "ok")
    return (
      <ProblemRow
        part="This team's players"
        message={"message" in loaded ? loaded.message : undefined}
        onRetry={ask}
      />
    );
  const team = loaded.league.teams.find((one) => one.teamId === String(props.team));
  if (team === undefined || team.players.length === 0)
    return <p class="otl-stand-wait">No players to show for {props.name}.</p>;
  const reserve = new Set(team.reserve);
  return (
    <>
      <ul class="otl-stand-players" aria-label={`${props.name}'s players`}>
        {rosterOrder(team).map((player) => (
          <li key={player.playerId} class="ot-taps">
            <Tap player={player} />
            <span class="otl-stand-who">
              <strong>{player.name}</strong>{" "}
              <PlayerMeta
                player={player}
                marks={reserve.has(player.playerId) && <span class="otl-stand-ir">Reserve</span>}
              />
            </span>
            {player.unrated === true ? (
              <span class="otl-fig-under">not rated</span>
            ) : (
              <span class="otl-fig">
                <span class="otl-fig-num">{player.rosPoints.toFixed(0)}</span>{" "}
                <span class="otl-fig-under">pts</span>
              </span>
            )}
          </li>
        ))}
      </ul>
      <p class="otl-note">
        Points expected over the next {loaded.league.weeksCounted}{" "}
        {loaded.league.weeksCounted === 1 ? "week" : "weeks"}. Tap a player's picture for his view.
      </p>
    </>
  );
}
