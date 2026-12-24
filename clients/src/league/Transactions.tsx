/**
 * The season's trades and pickups, graded by who really benefited: each side's real
 * starting lineup points against the same team had the move never happened.
 */
import { Stale } from "./Stale";
import type { JSX } from "preact";

import { More } from "./More";
import { useEffect, useState } from "preact/hooks";

import type { CardMoveOut, TransactionCard } from "../core/api.gen";
import { Avatar, Avatars } from "./Avatars";
import { Charts } from "./Charts";
import { leaderboard, type Highlight } from "./insights";
import { teamLabel } from "./names";
import { Profiles } from "./Profiles";
import { LuckPanel } from "./Luck";
import { useRecapDraft } from "./DraftVsReality";
import { Recap } from "./Recap";
import { RegretPanel } from "./Regret";
import { WhatIf } from "./WhatIf";
import { loadTransactions, type LeagueFetch, type LoadedCard, type Platform } from "./load";
import { Loading } from "./Loading";
import { NeedsKey } from "./NeedsKey";
import { plural } from "./plural";

export interface TransactionsProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly onKey: (key: string) => void;
  /** Which view of the graded card: the moves (default), manager profiles or the recap. */
  readonly as?: "moves" | "managers" | "recap" | "whatif" | "regret" | "luck";
}

const SHOWN = 8;

/** Why the what-if tab is empty: no trades, no games yet, or an extension too old to read
 * the ESPN schedule. */
export const NO_WHATIF =
  "No what-if standings yet: the league needs at least one trade and one played head-to-head " +
  "week. For ESPN, the extension must be from after 16 Dec 2026.";

/** The same for a Sleeper league, which has no extension to be too old. */
export const NO_WHATIF_SLEEPER =
  "No what-if standings yet: the league needs at least one trade and one played head-to-head week.";

export function Transactions(props: TransactionsProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId } = props;
  const [loaded, setLoaded] = useState<LoadedCard | null>(null);
  const [attempt, setAttempt] = useState(0);
  const draft = useRecapDraft(fetch, serverUrl, token, platform, leagueId, props.as === "recap");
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
  if (loaded === null) return <Loading>Grading your league's moves…</Loading>;
  if (loaded.kind === "needs-key") {
    return <NeedsKey wrongKey={loaded.wrongKey} />;
  }
  if (loaded.kind === "stale") return <Stale message={loaded.message} />;
  if (loaded.kind !== "ok") {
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
  if (props.as === "luck") {
    const names = loaded.card.teamNames;
    return (
      <LuckPanel luck={loaded.card.luck} label={(t) => teamLabel(names, t)} platform={platform} />
    );
  }
  if (props.as === "regret") {
    return (
      <RegretPanel
        regret={loaded.card.regret}
        label={(team) => teamLabel(loaded.card.teamNames, team)}
      />
    );
  }
  if (props.as === "whatif") {
    const whatif = loaded.card.whatif;
    return whatif === null || whatif === undefined ? (
      <p class="ots-status">{platform === "espn" ? NO_WHATIF : NO_WHATIF_SLEEPER}</p>
    ) : (
      <WhatIf whatif={whatif} names={loaded.card.teamNames} />
    );
  }
  if (props.as === "recap")
    return (
      <Recap
        input={{
          transactions: loaded.card,
          ...(draft === undefined ? {} : { draft }),
          teamName: (team) => teamLabel(loaded.card.teamNames, team),
        }}
      />
    );
  return <CardView card={loaded.card} />;
}

export function pickedUp(move: CardMoveOut): string {
  return move.sides.map((side) => side.gets.join(", ")).join(" / ");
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
  const names = card.teamNames;
  const trades = card.moves.filter((m) => m.kind === "trade");
  const pickups = card.moves.filter((m) => m.kind !== "trade");
  const best = [...pickups].sort((a, b) => b.swing - a.swing);
  return (
    <>
      <More label="How to read this">
        <p class="otl-note">
          Every number is <strong>starting-lineup points</strong>. For each move we replay your
          league's real weeks twice: once with the move, once as if it never happened. The
          difference is the points the move added (or cost) that team. On a trade, the "gap" is how
          far apart the two teams' numbers are.
        </p>
      </More>
      <Highlights card={card} />
      <Charts card={card} />
      <TradesSection card={card} trades={trades} />
      <Pickups moves={best} names={names} />
      <TeamsTable card={card} />
    </>
  );
}

/** The first `SHOWN` rows, and a button to show every row (nothing stays hidden). */
export function ShowAll<T>(props: {
  readonly items: readonly T[];
  readonly what: string;
  readonly children: (shown: readonly T[]) => JSX.Element;
}): JSX.Element {
  const { items, what, children } = props;
  const [all, setAll] = useState(false);
  const shown = all ? items : items.slice(0, SHOWN);
  return (
    <>
      {children(shown)}
      {items.length > SHOWN && (
        <button
          type="button"
          class="otl-refresh otl-show-all"
          aria-expanded={all}
          onClick={() => setAll((open) => !open)}
        >
          {all ? `Show the top ${SHOWN} ${what}` : `Show all ${items.length} ${what}`}
        </button>
      )}
    </>
  );
}

function TradesSection(props: {
  readonly card: TransactionCard;
  readonly trades: readonly CardMoveOut[];
}): JSX.Element {
  const { card, trades } = props;
  return (
    <section class="ots-card" aria-labelledby="otl-trades-title">
      <h2 id="otl-trades-title" data-page-heading>
        Trades, biggest gap first
      </h2>
      {trades.length === 0 ? (
        <p>No completed trades yet.</p>
      ) : (
        <ShowAll items={trades} what="trades">
          {(shown) => (
            <ol class="otl-moves">
              {shown.map((move, index) => (
                <TradeItem key={index} move={move} names={card.teamNames} />
              ))}
            </ol>
          )}
        </ShowAll>
      )}
      <p class="otl-note">
        Graded on {plural(card.weeksGraded, "played week")}. A trade is judged by the starting
        lineup a manager could have set, with the trade against the same roster without it: starters
        are picked by their average over the weeks they played this season, then paid what they
        really scored that week. A bench player's one huge week doesn't count for a lineup nobody
        would have set, and the roster without the trade is cut to the real roster's size. Three bad
        players for one star still favors the star's team. Open spots count as a replacement-level
        pickup.
      </p>
    </section>
  );
}

function Pickups(props: {
  readonly moves: readonly CardMoveOut[];
  readonly names: Readonly<Partial<Record<string, string>>> | undefined;
}): JSX.Element {
  const { moves: best, names } = props;
  return (
    <section class="ots-card" aria-labelledby="otl-pickups-title">
      <h2 id="otl-pickups-title">Best waiver and free-agent pickups</h2>
      <p class="otl-note otl-rank-note">
        Ranked by points above replacement in the starting lineup, not by the player's own points: a
        pickup who starts many weeks over the player he replaced beats one who scores more but sits
        on the bench.
      </p>
      {best.length === 0 ? (
        <p>No pickups yet.</p>
      ) : (
        <ShowAll items={best} what="pickups">
          {(shown) => (
            <ol class="otl-moves">
              {shown.map((move, index) => {
                const side = move.sides[0] as CardMoveOut["sides"][number];
                return (
                  <li key={index} class="otl-move otl-pickup">
                    <Avatars names={side.gets} photos={side.getsPhotos} />
                    <div class="otl-pickup-text">
                      <strong>{side.gets.length === 0 ? "A pickup" : side.gets.join(", ")}</strong>
                      <span class="otl-why">
                        {teamLabel(names, side.team)} · week {move.week}
                        {side.gives.length > 0 ? ` · dropped ${side.gives.join(", ")}` : ""}
                      </span>
                    </div>
                    <span class={`otl-gain ${tone(move.swing)}`}>{points(move.swing)} pts</span>
                  </li>
                );
              })}
            </ol>
          )}
        </ShowAll>
      )}
    </section>
  );
}

function TeamsTable(props: { readonly card: TransactionCard }): JSX.Element {
  const { card } = props;
  const names = card.teamNames;
  return (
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
              <td>{teamLabel(names, team.team)}</td>
              <td class="num">{points(team.trades)}</td>
              <td class="num">{points(team.waivers)}</td>
              <td class="num">{points(team.total)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p class="otl-note">Points of starting lineup, over the weeks after each move.</p>
    </section>
  );
}

export function tone(value: number): string {
  return value > 0 ? "otl-up" : value < 0 ? "otl-down" : "otl-flat";
}

function Highlights(props: { readonly card: TransactionCard }): JSX.Element | null {
  const { card } = props;
  const names = card.teamNames;
  const board = leaderboard(card);
  const tiles: JSX.Element[] = [];
  if (board.bestTrader !== null) {
    tiles.push(
      <li key="best" class="otl-tile">
        <span class="otl-tile-label">Best trader</span>
        <strong>{teamLabel(names, board.bestTrader.team)}</strong>
        <span class="otl-gain otl-up">{points(board.bestTrader.points)} pts from trades</span>
      </li>,
    );
  }
  if (board.worstTrader !== null) {
    tiles.push(
      <li key="worst" class="otl-tile">
        <span class="otl-tile-label">Worst trader</span>
        <strong>{teamLabel(names, board.worstTrader.team)}</strong>
        <span class="otl-gain otl-down">{points(board.worstTrader.points)} pts from trades</span>
      </li>,
    );
  }
  if (board.bestPickup !== null) tiles.push(pickupTile(board.bestPickup, names));
  if (board.biggestTrade !== null) {
    const move = board.biggestTrade;
    const star = move.sides.find((s) => s.team === move.winner) ?? move.sides[0];
    tiles.push(
      <li key="trade" class="otl-tile">
        <span class="otl-tile-label">Biggest trade gap</span>
        {star !== undefined && <Avatars names={star.gets} photos={star.getsPhotos} />}
        <strong>
          {move.winner === null ? "Even trade" : `${teamLabel(names, move.winner)} won`}, week{" "}
          {move.week}
        </strong>
        <span class="otl-gain otl-up">{points(Math.abs(move.swing))} pts gap</span>
      </li>,
    );
  }
  if (tiles.length === 0) return null;
  return (
    <section class="ots-card" aria-labelledby="otl-lead-title">
      <h2 id="otl-lead-title" data-page-heading>
        League leaderboard
      </h2>
      <ul class="otl-tiles">{tiles}</ul>
    </section>
  );
}

function pickupTile(
  pick: Highlight,
  names: Readonly<Partial<Record<string, string>>> | undefined,
): JSX.Element {
  return (
    <li key="pickup" class="otl-tile">
      <span class="otl-tile-label">Best pickup</span>
      <Avatars names={pick.side.gets} photos={pick.side.getsPhotos} />
      <strong>{pick.side.gets.join(", ") || "A pickup"}</strong>
      <span class="otl-why">
        {teamLabel(names, pick.side.team)}, week {pick.move.week}
      </span>
      <span class="otl-gain otl-up">{points(pick.side.gain)} pts</span>
    </li>
  );
}

function SideColumn(props: {
  readonly side: CardMoveOut["sides"][number];
  readonly names: Readonly<Partial<Record<string, string>>> | undefined;
  readonly winner: boolean;
}): JSX.Element {
  const { side, names, winner } = props;
  return (
    <div class={`otl-side ${winner ? "otl-won" : ""}`}>
      <div class="otl-side-head">
        <span class="otl-team">{teamLabel(names, side.team)}</span>
        <span class={`otl-gain ${tone(side.gain)}`}>{points(side.gain)} pts</span>
      </div>
      <p class="otl-side-label">Got</p>
      {side.gets.length === 0 ? (
        <p class="otl-nothing">nothing</p>
      ) : (
        <ul class="otl-players">
          {side.gets.map((name, i) => (
            <li key={`${name}-${i}`}>
              <Avatar name={name} photo={side.getsPhotos?.[i] ?? ""} />
              <span>{name}</span>
            </li>
          ))}
        </ul>
      )}
      {side.gives.length > 0 && (
        <>
          <p class="otl-side-label">Gave up</p>
          <p class="otl-gave">{side.gives.join(", ")}</p>
        </>
      )}
    </div>
  );
}

function TradeItem(props: {
  readonly move: CardMoveOut;
  readonly names: Readonly<Partial<Record<string, string>>> | undefined;
}): JSX.Element {
  const { move, names } = props;
  return (
    <li class="otl-move otl-trade">
      <div class="otl-trade-head">
        <strong>
          {move.winner === null ? "Even trade" : `${teamLabel(names, move.winner)} won the trade`} ·
          week {move.week}
        </strong>
        <span class="otl-gap">{points(Math.abs(move.swing))} pts gap</span>
      </div>
      <div class="otl-sides">
        {move.sides.map((side) => (
          <SideColumn
            key={side.team}
            side={side}
            names={names}
            winner={side.team === move.winner}
          />
        ))}
      </div>
      <span class="otl-why">
        {move.sides.map((s) => `${teamLabel(names, s.team)} ${points(s.gain)}`).join(" vs ")} pts
        over the weeks after the trade.
      </span>
    </li>
  );
}
