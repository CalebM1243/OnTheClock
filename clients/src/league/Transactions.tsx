/**
 * The season's trades and pickups, graded by who really benefited: each side's real
 * starting lineup points against the same team had the move never happened.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { CardMoveOut, TransactionCard } from "../core/api.gen";
import { Profiles } from "./Profiles";
import { Recap } from "./Recap";
import { loadTransactions, type LeagueFetch, type LoadedCard, type Platform } from "./load";

export interface TransactionsProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly onKey: (key: string) => void;
  /** Which view of the graded card: the moves (default), manager profiles or the recap. */
  readonly as?: "moves" | "managers" | "recap";
}

const SHOWN = 8;

export function Transactions(props: TransactionsProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId } = props;
  const [loaded, setLoaded] = useState<LoadedCard | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadTransactions(fetch, serverUrl, token, platform, leagueId).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, attempt]);
  if (loaded === null) return <p class="ots-status">Grading your league's moves…</p>;
  if (loaded.kind === "needs-key") {
    return (
      <p class="otd-problem" role="alert">
        Enter your access key on the Waivers tab first.
      </p>
    );
  }
  if (loaded.kind === "problem") {
    return (
      <div class="ots-status">
        <p class="otd-problem" role="alert">
          {loaded.message}
        </p>
        <button type="button" onClick={() => setAttempt((n) => n + 1)}>
          Try again
        </button>
      </div>
    );
  }
  if (props.as === "managers") {
    const names = loaded.card.teamNames;
    return <Profiles profiles={loaded.card.profiles ?? []} label={(t) => teamLabel(names, t)} />;
  }
  if (props.as === "recap")
    return (
      <Recap
        input={{
          transactions: loaded.card,
          teamName: (team) => teamLabel(loaded.card.teamNames, team),
        }}
      />
    );
  return <CardView card={loaded.card} />;
}

export function pickedUp(move: CardMoveOut): string {
  return move.sides.map((side) => side.gets.join(", ")).join(" / ");
}

/** The team's own name where the platform gave one, else "Team 3". */
export function teamLabel(
  names: Readonly<Partial<Record<string, string>>> | undefined,
  team: number,
): string {
  return names?.[String(team)] ?? `Team ${team}`;
}

/** One side of a move in words: "Little Lambs got A, B for C" ("Team 3 got ..." if unnamed). */
export function sideText(
  side: CardMoveOut["sides"][number],
  names?: Readonly<Partial<Record<string, string>>>,
): string {
  const got = side.gets.length === 0 ? "nothing" : side.gets.join(", ");
  const gave = side.gives.length === 0 ? "" : ` for ${side.gives.join(", ")}`;
  return `${teamLabel(names, side.team)} got ${got}${gave}`;
}

export function points(value: number): string {
  const rounded = value.toFixed(1);
  return value > 0 ? `+${rounded}` : rounded;
}

function CardView(props: { readonly card: TransactionCard }): JSX.Element {
  const { card } = props;
  const trades = card.moves.filter((m) => m.kind === "trade");
  const pickups = card.moves.filter((m) => m.kind !== "trade");
  const best = [...pickups].sort((a, b) => b.swing - a.swing).slice(0, SHOWN);
  return (
    <>
      <section class="ots-card" aria-labelledby="otl-trades-title">
        <h2 id="otl-trades-title">Trades, biggest swing first</h2>
        {trades.length === 0 ? (
          <p>No completed trades yet.</p>
        ) : (
          <ol class="otl-moves">
            {trades.slice(0, SHOWN).map((move, index) => (
              <TradeItem key={index} move={move} names={card.teamNames} />
            ))}
          </ol>
        )}
        <p class="otl-note">
          Each number is starting-lineup points a team gained (or lost) from the move over the weeks
          after it, compared with the same roster had the move never happened. "Apart" is how far
          apart the two teams' numbers are.
        </p>
        <p class="otl-note">
          Graded on {card.weeksGraded} played weeks. A trade is judged by each team's best starting
          lineup with the trade against the same roster without it, so three bad players for one
          star favors the star's team. Open spots count as a replacement-level pickup.
        </p>
      </section>
      <section class="ots-card" aria-labelledby="otl-pickups-title">
        <h2 id="otl-pickups-title">Best waiver and free-agent pickups</h2>
        {best.length === 0 ? (
          <p>No pickups yet.</p>
        ) : (
          <ol class="otl-moves">
            {best.map((move, index) => (
              <li key={index} class="otl-move">
                <strong>
                  {sideText(move.sides[0] as CardMoveOut["sides"][number], card.teamNames)}
                </strong>
                <span class="otl-gain">{points(move.swing)} pts</span>
                <span class="otl-why">Week {move.week}</span>
              </li>
            ))}
          </ol>
        )}
      </section>
      <section class="ots-card" aria-labelledby="otl-teams-title">
        <h2 id="otl-teams-title">Who played the market best</h2>
        <table class="otl-table">
          <thead>
            <tr>
              <th scope="col">Team</th>
              <th scope="col">Trades</th>
              <th scope="col">Pickups</th>
              <th scope="col">Total</th>
            </tr>
          </thead>
          <tbody>
            {card.teams.map((team) => (
              <tr key={team.team}>
                <td>{teamLabel(card.teamNames, team.team)}</td>
                <td class="num">{points(team.trades)}</td>
                <td class="num">{points(team.waivers)}</td>
                <td class="num">{points(team.total)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p class="otl-note">Points of starting lineup, over the weeks after each move.</p>
      </section>
    </>
  );
}

function TradeItem(props: {
  readonly move: CardMoveOut;
  readonly names: Readonly<Partial<Record<string, string>>> | undefined;
}): JSX.Element {
  const { move, names } = props;
  return (
    <li class="otl-move">
      <strong>
        {move.winner === null ? "Even trade" : `${teamLabel(names, move.winner)} won the trade`} ·
        week {move.week}
      </strong>
      <span class="otl-gain">{points(move.swing)} pts apart</span>
      {move.sides.map((side) => (
        <span key={side.team} class="otl-why">
          {sideText(side, names)}: {points(side.gain)} pts
        </span>
      ))}
    </li>
  );
}
