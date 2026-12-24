/**
 * The season's trades and pickups, graded by who really benefited: each side's real
 * starting lineup points against the same team had the move never happened.
 */
import { Stale } from "./Stale";
import type { JSX } from "preact";

import { More } from "./More";
import { useEffect, useState } from "preact/hooks";

import type { CardMoveOut, TransactionCard } from "../core/api.gen";
import { TeamDisc } from "../site/TeamDisc";
import { Faces, Face } from "./faces";
import { Charts } from "./Charts";
import { leaderboard, type Highlight } from "./insights";
import { markMine, teamLabel, type TeamNames as Names } from "./names";
import { Figure, toneOf, type Tone } from "./TeamRow";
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
  /** The Sleeper username, to mark the person's own team. */
  readonly username?: string | undefined;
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

/** The graded card and a way to read it again. */
function useCard(props: TransactionsProps): readonly [LoadedCard | null, () => void] {
  const { serverUrl, fetch, token, platform, leagueId, username } = props;
  const [loaded, setLoaded] = useState<LoadedCard | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadTransactions(fetch, serverUrl, token, platform, leagueId, undefined, username).then(
      (result) => {
        if (live) setLoaded(result);
      },
    );
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, username, attempt]);
  return [loaded, () => setAttempt((n) => n + 1)];
}

export function Transactions(props: TransactionsProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId, username } = props;
  const [loaded, retry] = useCard(props);
  const draft = useRecapDraft(
    fetch,
    serverUrl,
    token,
    platform,
    leagueId,
    props.as === "recap",
    username,
  );
  if (loaded === null) return <Loading>Grading your league's moves…</Loading>;
  if (loaded.kind !== "ok") return <NotRead loaded={loaded} retry={retry} />;
  // The recap is text for a group chat, where "(you)" would be wrong.
  const card = props.as === "recap" ? loaded.card : marked(loaded.card);
  if (props.as === "managers") {
    const names = card.teamNames;
    return <Profiles profiles={card.profiles ?? []} label={(t) => teamLabel(names, t)} />;
  }
  if (props.as === "luck") {
    const names = card.teamNames;
    return <LuckPanel luck={card.luck} label={(t) => teamLabel(names, t)} platform={platform} />;
  }
  if (props.as === "regret") {
    return <RegretPanel regret={card.regret} label={(team) => teamLabel(card.teamNames, team)} />;
  }
  if (props.as === "whatif") {
    const whatif = card.whatif;
    return whatif === null || whatif === undefined ? (
      <p class="ots-status">{platform === "espn" ? NO_WHATIF : NO_WHATIF_SLEEPER}</p>
    ) : (
      <WhatIf whatif={whatif} names={card.teamNames} />
    );
  }
  if (props.as === "recap")
    return (
      <Recap
        input={{
          transactions: card,
          ...(draft === undefined ? {} : { draft }),
          teamName: (team) => teamLabel(card.teamNames, team),
        }}
      />
    );
  return <CardView card={card} />;
}

/** Why there is no card: a key, an old extension, or a read to try again. */
function NotRead(props: {
  readonly loaded: Exclude<LoadedCard, { kind: "ok" }>;
  readonly retry: () => void;
}): JSX.Element {
  const { loaded, retry } = props;
  if (loaded.kind === "needs-key") {
    return <NeedsKey wrongKey={loaded.wrongKey} />;
  }
  if (loaded.kind === "stale") return <Stale message={loaded.message} />;
  return (
    <div class="ots-status">
      <p class="otd-problem" role="alert">
        {loaded.message}
      </p>
      <button type="button" onClick={retry}>
        Try again
      </button>
    </div>
  );
}

/** The card with "(you)" on the person's own team. */
function marked(card: TransactionCard): TransactionCard {
  const teamNames = markMine(card.teamNames, card.myTeam);
  return teamNames === card.teamNames ? card : { ...card, teamNames: { ...teamNames } };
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
    <div class="otl-page">
      <Highlights card={card} />
      <TradesSection card={card} trades={trades} />
      <Pickups moves={best} names={names} />
      <Charts card={card} />
      <TeamsTable card={card} />
      <More label="How to read this">
        <p class="otl-note">
          Every number is <strong>starting-lineup points</strong>. For each move we replay your
          league's real weeks twice: once with the move, once as if it never happened. The
          difference is the points the move added (or cost) that team. On a trade, the "gap" is how
          far apart the two teams' numbers are.
        </p>
      </More>
    </div>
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
            <ol class="otl-teams otl-trades">
              {shown.map((move, index) => (
                <TradeItem key={index} move={move} names={card.teamNames} />
              ))}
            </ol>
          )}
        </ShowAll>
      )}
      <More label="How trades are graded">
        <p class="otl-note">
          Graded on {plural(card.weeksGraded, "played week")}. A trade is judged by the starting
          lineup a manager could have set, with the trade against the same roster without it:
          starters are picked by their average over the weeks they played this season, then paid
          what they really scored that week. A bench player's one huge week doesn't count for a
          lineup nobody would have set, and the roster without the trade is cut to the real roster's
          size. Three bad players for one star still favors the star's team. Open spots count as a
          replacement-level pickup.
        </p>
      </More>
    </section>
  );
}

function Pickups(props: {
  readonly moves: readonly CardMoveOut[];
  readonly names: Names;
}): JSX.Element {
  const { moves: best, names } = props;
  return (
    <section class="ots-card" aria-labelledby="otl-pickups-title">
      <h2 id="otl-pickups-title">Best waiver and free-agent pickups</h2>
      {best.length === 0 ? (
        <p>No pickups yet.</p>
      ) : (
        <ShowAll items={best} what="pickups">
          {(shown) => (
            <ol class="otl-teams">
              {shown.map((move, index) => {
                const side = move.sides[0] as CardMoveOut["sides"][number];
                return (
                  <li key={index} class="otl-pickup">
                    <Faces names={side.gets} players={side.getsPlayers} />
                    <div class="otl-team-words">
                      <strong class="otl-team-name">
                        {side.gets.length === 0 ? "A pickup" : side.gets.join(", ")}
                      </strong>
                      <span class="otl-team-sub">
                        {teamLabel(names, side.team)} · week {move.week}
                        {side.gives.length > 0 ? ` · dropped ${side.gives.join(", ")}` : ""}
                      </span>
                    </div>
                    <Figure tone={toneOf(move.swing)}>{points(move.swing)} pts</Figure>
                  </li>
                );
              })}
            </ol>
          )}
        </ShowAll>
      )}
      <More label="How pickups are ranked">
        <p class="otl-note">
          Ranked by points above replacement in the starting lineup, not by the player's own points:
          a pickup who starts many weeks over the player he replaced beats one who scores more but
          sits on the bench.
        </p>
      </More>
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
              <td>
                <span class="otl-cell-team">
                  <TeamDisc team={team.team} name={teamLabel(names, team.team)} size="s" />
                  <span>{teamLabel(names, team.team)}</span>
                </span>
              </td>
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

function Highlights(props: { readonly card: TransactionCard }): JSX.Element | null {
  const { card } = props;
  const names = card.teamNames;
  const { bestTrader, worstTrader, bestPickup, biggestTrade } = leaderboard(card);
  if ([bestTrader, worstTrader, bestPickup, biggestTrade].every((one) => one === null)) return null;
  return (
    <section class="ots-card otl-leadcard" aria-labelledby="otl-lead-title">
      <h2 id="otl-lead-title" data-page-heading>
        League leaderboard
      </h2>
      <ul class="otl-tiles">
        {[
          { kicker: "Best trader", at: bestTrader },
          { kicker: "Worst trader", at: worstTrader },
        ].map(({ kicker, at }) =>
          at === null ? null : (
            <Tile
              key={kicker}
              kicker={kicker}
              title={teamLabel(names, at.team)}
              picture={<TeamDisc team={at.team} name={teamLabel(names, at.team)} />}
              under="pts from trades"
              value={points(at.points)}
              tone={toneOf(at.points)}
            />
          ),
        )}
        {bestPickup !== null && <PickupTile pick={bestPickup} names={names} />}
        {biggestTrade !== null && <GapTile move={biggestTrade} names={names} />}
      </ul>
    </section>
  );
}

function Tile(props: {
  readonly kicker: string;
  readonly title: string;
  readonly picture: JSX.Element | null;
  readonly sub?: string;
  readonly value: string;
  readonly under: string;
  readonly tone: Tone;
}): JSX.Element {
  return (
    <li>
      {props.picture}
      <span class="otl-team-words">
        <span class="otl-kicker">{props.kicker}</span>
        <strong class="otl-team-name">{props.title}</strong>
        {props.sub !== undefined && <span class="otl-team-sub">{props.sub}</span>}
      </span>
      <Figure tone={props.tone} under={props.under}>
        {props.value}
      </Figure>
    </li>
  );
}

function PickupTile(props: { readonly pick: Highlight; readonly names: Names }): JSX.Element {
  const { side, move } = props.pick;
  return (
    <Tile
      kicker="Best pickup"
      title={side.gets.join(", ") || "A pickup"}
      picture={<Faces names={side.gets} players={side.getsPlayers} />}
      sub={`${teamLabel(props.names, side.team)}, week ${move.week}`}
      value={points(side.gain)}
      under="pts"
      tone={toneOf(side.gain)}
    />
  );
}

function GapTile(props: { readonly move: CardMoveOut; readonly names: Names }): JSX.Element {
  const { move, names } = props;
  const winner = move.winner;
  return (
    <Tile
      kicker="Biggest trade gap"
      title={winner === null ? "Even trade" : `${teamLabel(names, winner)} won`}
      picture={winner === null ? null : <TeamDisc team={winner} name={teamLabel(names, winner)} />}
      sub={`Week ${move.week}`}
      value={points(Math.abs(move.swing))}
      under="pts gap"
      tone="flat"
    />
  );
}

/** What one team got and gave, with what it was worth to that team. */
function SideColumn(props: {
  readonly side: CardMoveOut["sides"][number];
  readonly names: Names;
}): JSX.Element {
  const { side, names } = props;
  const name = teamLabel(names, side.team);
  return (
    <div class="otl-side">
      <div class="otl-side-head">
        <TeamDisc team={side.team} name={name} size="s" />
        <span class="otl-team-name">{name}</span>
      </div>
      <Figure tone={toneOf(side.gain)}>{points(side.gain)} pts</Figure>
      <p class="otl-side-label">Got</p>
      {side.gets.length === 0 ? (
        <p class="otl-gave">nothing</p>
      ) : (
        <ul class="otl-players">
          {side.gets.map((name, i) => (
            <li key={`${name}-${i}`}>
              <Face name={name} player={side.getsPlayers?.[i]} />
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

function TradeItem(props: { readonly move: CardMoveOut; readonly names: Names }): JSX.Element {
  const { move, names } = props;
  return (
    <li class="otl-trade">
      <div class="otl-trade-head">
        <span class="otl-team-words">
          <strong class="otl-trade-title">
            {move.winner === null ? "Even trade" : `${teamLabel(names, move.winner)} won the trade`}
          </strong>
          <span class="otl-team-sub">Week {move.week}, points over the weeks after it</span>
        </span>
        <Figure under="pts gap">{points(Math.abs(move.swing))}</Figure>
      </div>
      <div class="otl-sides">
        {move.sides.map((side) => (
          <SideColumn key={side.team} side={side} names={names} />
        ))}
      </div>
    </li>
  );
}
