/**
 * One team's players, in its view (TeamSheet.tsx): who it has, best first by the points we
 * expect from each over the rest of the season, each opening his own view. The league's
 * rosters are read once, when the first team is opened (the answer the Trades page uses).
 */
import type { JSX } from "preact";

import type { TradePlayerOut, TradeTeamOut } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { ProblemRow } from "../site/Problem";
import { PlayerMeta } from "../ui/PlayerMeta";
import type { LeagueFetch, Platform } from "./load";
import type { LoadedTradeLeague } from "./trade-load";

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
  /** Asks again after a failure. */
  readonly ask: () => void;
}

/** His players, best first; those we don't rate after the rest, by name. A finished
 * league's by the season's points, those without any known last. */
export function rosterOrder(team: TradeTeamOut, over = false): TradePlayerOut[] {
  const unknown = (p: TradePlayerOut): number =>
    Number(over ? typeof p.seasonPoints !== "number" : p.unrated === true);
  const points = (p: TradePlayerOut): number => (over ? (p.seasonPoints ?? 0) : p.rosPoints);
  return [...team.players].sort(
    (a, b) => unknown(a) - unknown(b) || points(b) - points(a) || a.name.localeCompare(b.name),
  );
}

/** His number: the season's points once it is over, else what we expect. */
function Points(props: { readonly player: TradePlayerOut; readonly over: boolean }) {
  const { player, over } = props;
  if (!over && player.unrated === true) return <span class="otl-fig-under">not rated</span>;
  const value = over ? player.seasonPoints : player.rosPoints;
  if (typeof value !== "number") return null;
  return (
    <span class="otl-fig">
      <span class="otl-fig-num">{value.toFixed(0)}</span> <span class="otl-fig-under">pts</span>
    </span>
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
  const over = typeof loaded.league.over === "string";
  const weeks = loaded.league.weeksCounted;
  return (
    <>
      <ul class="otl-stand-players" aria-label={`${props.name}'s players`}>
        {rosterOrder(team, over).map((player) => (
          <li key={player.playerId} class="ot-taps">
            <Tap player={player} />
            <span class="otl-stand-who">
              <strong>{player.name}</strong>{" "}
              <PlayerMeta
                player={player}
                marks={reserve.has(player.playerId) && <span class="otl-stand-ir">Reserve</span>}
              />
            </span>
            <Points player={player} over={over} />
          </li>
        ))}
      </ul>
      <p class="otl-note">
        {over
          ? "Points this season."
          : `Points expected over the next ${weeks} ${weeks === 1 ? "week" : "weeks"}.`}{" "}
        Tap a player's picture for his view.
      </p>
    </>
  );
}
