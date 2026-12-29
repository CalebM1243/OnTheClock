/**
 * The season's trades and pickups, graded by who really benefited: each side's real
 * starting lineup points against the same team had the move never happened.
 */
import { Problem } from "../site/Problem";
import { BeforeWeekOne } from "./BeforeWeekOne";
import { NO_MATCHUPS_START } from "./season-over";
import { chatLeague } from "./ChatCopy";
import type { ChatFacts } from "./chat-text";
import { LiveStandingsPanel, StandingsPanel } from "./Standings";
import { Lately } from "./Lately";
import { loadActivity, type LoadedActivity } from "./activity-load";
import { useHold } from "../ui/hold";
import type { TabProps } from "./types";
import type { RosterAsking } from "./TeamRoster";
import { Stale } from "./Stale";
import type { JSX } from "preact";

import { Empty } from "../site/Empty";
import { More } from "./More";
import { useEffect, useState } from "preact/hooks";

import type { CardMoveOut, TransactionCard } from "../core/api.gen";
import { TeamDisc } from "../site/TeamDisc";
import { WHAT } from "../site/league-what-rows";
import { TeamTap } from "./TeamTap";
import { Faces, Face } from "./faces";
import { withNames } from "../player/Tap";
import { Charts } from "./Charts";
import {
  extrasWords,
  aboutEven,
  halfRated,
  hasExtras,
  leaderboard,
  nothingBut,
  type Highlight,
} from "./insights";
import { listed } from "../core/idp";
import { markMine, teamLabel, type TeamNames as Names } from "./names";
import { Figure, toneOf, type Tone } from "./TeamRow";
import { ShowAll } from "./ShowAll";
import { Profiles } from "./Profiles";
import { AllLeague } from "./AllLeague";
import { LuckPanel } from "./Luck";
import { RecapPanel } from "./RecapPanel";
import { RegretPanel } from "./Regret";
import { WhatIf } from "./WhatIf";
import { WhatIfPage } from "./WhatIfPage";
import { WeekByWeek } from "./WeekByWeek";
import { loadTransactions, type LeagueFetch, type LoadedCard, type Platform } from "./load";
import { Loading } from "./Loading";
import { NeedsKey } from "./NeedsKey";
import { useMoreLines } from "./more-facts";
import { cardLines } from "./more-lines";
import { plural } from "./plural";
import { useTwoColumns } from "./two-columns";

export interface TransactionsProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly onKey: (key: string) => void;
  /** Sleeper: whose team it is, for the recap and the More list. */
  readonly username?: string | undefined;
  /** What Standings needs to add this week's scores; without it, it shows the card alone. */
  readonly page?: Pick<TabProps, "storage" | "now" | "onOpenTab"> | undefined;
  /** Which view of the graded card: the moves (default), manager profiles or the recap. */
  readonly as?:
    | "moves"
    | "managers"
    | "recap"
    | "stars"
    | "whatif"
    | "regret"
    | "luck"
    | "standings"
    | "weekly";
}

/** The report card says it beside lineup regret, which best ball has none of. */
const isBestBall = (card: TransactionCard): boolean => card.regret?.bestBall === true;

/** Whether the page shows the newest moves over the graded ones. */
const showsLately = (props: TransactionsProps): boolean =>
  (props.as === undefined || props.as === "moves") &&
  props.page !== undefined &&
  props.platform !== "yahoo";

/** The newest moves stand over the graded ones: asked for with them, not after, so that they
 * don't push them down. */
function useNewest(props: TransactionsProps): LoadedActivity | undefined {
  const { serverUrl, fetch, token, platform, leagueId } = props;
  const wanted = showsLately(props);
  const [newest, setNewest] = useState<LoadedActivity | undefined>(undefined);
  useEffect(() => {
    setNewest(undefined);
    if (!wanted) return undefined;
    let live = true;
    void loadActivity(fetch, serverUrl, token, platform, leagueId).then((loaded) => {
      if (live) setNewest(loaded);
    });
    return () => {
      live = false;
    };
  }, [wanted, fetch, serverUrl, token, platform, leagueId]);
  return newest;
}

/** The graded card, and the newest moves where the page shows them: held back together. */
function useCard(props: TransactionsProps) {
  const { serverUrl, fetch, token, platform, leagueId, username } = props;
  const [loaded, setLoaded] = useState<LoadedCard | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadTransactions(fetch, serverUrl, token, platform, leagueId, username).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, username, attempt]);
  const card = loaded?.kind === "ok" ? loaded.card : undefined;
  useMoreLines(leagueId, card === undefined ? undefined : cardLines(card));
  const newest = useNewest(props);
  const hold = useHold(card !== undefined, newest !== undefined || !showsLately(props));
  return { loaded: hold ? null : loaded, newest, again: () => setAttempt((n) => n + 1) };
}

export function Transactions(props: TransactionsProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId, username } = props;
  const { loaded, newest, again } = useCard(props);
  if (loaded?.kind !== "ok") return <NoCard loaded={loaded} page={props.as} onRetry={again} />;
  // The recap is text for a group chat, where "(you)" would be wrong. The all-league team
  // marks the names itself, and copies them unmarked.
  const unmarked = props.as === "recap" || props.as === "stars";
  const card = unmarked ? loaded.card : marked(loaded.card);
  if (props.as === "managers") {
    const names = card.teamNames;
    return (
      <Profiles
        profiles={card.profiles ?? []}
        label={(t) => teamLabel(names, t)}
        bestBall={isBestBall(card)}
        records={card.luck?.teams}
        regret={card.regret?.teams}
      />
    );
  }
  if (isRace(props.as)) {
    const asking = { fetch, serverUrl, token, platform, leagueId, username };
    const chat = {
      league: chatLeague(props.page?.storage, platform, leagueId),
      // From the card as it came: the marked one says "(you)".
      label: (t: number) => teamLabel(loaded.card.teamNames, t),
    };
    const race = { card, platform, asking, chat };
    return <Race {...race} as={props.as} page={props.page} />;
  }
  if (props.as === "whatif") return whatIf(card, platform);
  if (props.as === "recap") return <RecapPanel {...props} card={card} />;
  return <LastViews {...props} card={card} newest={newest} />;
}

/** The all-league team, or the moves themselves. */
function LastViews(
  props: TransactionsProps & {
    readonly card: TransactionCard;
    readonly newest: LoadedActivity | undefined;
  },
): JSX.Element {
  const { card } = props;
  if (props.as === "stars") return <AllLeague card={card} />;
  return <CardView card={card} lately={lately(props, card, props.newest)} />;
}

/** The what-if page: what the trades changed. */
function whatIf(card: TransactionCard, platform: Platform): JSX.Element {
  const whatif = card.whatif ?? null;
  const trades =
    whatif === null ? (
      <NoWhatIf card={card} platform={platform} />
    ) : (
      <WhatIf whatif={whatif} names={card.teamNames} mine={card.mine} moves={card.moves} />
    );
  return <WhatIfPage card={card} trades={trades} />;
}

/** The newest moves, where the page has somewhere to remember what was seen. */
function lately(
  props: TransactionsProps,
  card: TransactionCard,
  newest?: LoadedActivity,
): JSX.Element | null {
  const { serverUrl, fetch, token, platform, leagueId, page } = props;
  if (page === undefined) return null;
  const from = { serverUrl, fetch, token, platform, leagueId };
  const key = `${platform}.${leagueId}`;
  return (
    <Lately
      key={key}
      {...from}
      names={card.teamNames}
      storage={page.storage}
      now={page.now}
      first={newest}
    />
  );
}

const isRace = (as: TransactionsProps["as"]): as is "luck" | "standings" | "regret" | "weekly" =>
  as !== undefined && ["luck", "standings", "regret", "weekly"].includes(as);

/** The pages that list every team from the card: Luck, Standings, Lineup regret and Week
 * by week. */
function Race(props: {
  readonly card: TransactionCard;
  readonly platform: Platform;
  readonly as: "luck" | "standings" | "regret" | "weekly";
  readonly asking?: RosterAsking | undefined;
  readonly page: TransactionsProps["page"];
  readonly chat: ChatFacts;
}): JSX.Element {
  const { card, platform, chat } = props;
  const label = (team: number): string => teamLabel(card.teamNames, team);
  if (props.as === "regret")
    return <RegretPanel regret={card.regret} label={label} mine={card.mine} />;
  if (props.as === "luck")
    return (
      <LuckPanel luck={card.luck} label={label} platform={platform} mine={card.mine} chat={chat} />
    );
  if (props.as === "weekly") {
    const open = props.page?.onOpenTab;
    const shared = { luck: card.luck, regret: card.regret, label, platform, mine: card.mine };
    return <WeekByWeek {...shared} onOpenTab={open} />;
  }
  const standings = {
    luck: card.luck,
    label,
    platform,
    mine: card.mine,
    playoffTeams: card.whatif?.playoffTeams,
    regret: card.regret,
    chat,
  };
  const { asking, page } = props;
  if (asking === undefined || page === undefined) return <StandingsPanel {...standings} />;
  return (
    <LiveStandingsPanel
      {...standings}
      asking={asking}
      page={page}
      regularWeeks={card.whatif?.regularWeeks}
    />
  );
}

/** The card with "(you)" on the person's own team. */
function marked(card: TransactionCard): TransactionCard {
  const teamNames = markMine(card.teamNames, card.mine);
  return teamNames === card.teamNames ? card : { ...card, teamNames: { ...teamNames } };
}

/** What if without a trade to undo, or without the games to replay. */
function NoWhatIf(props: {
  readonly card: TransactionCard;
  readonly platform: Platform;
}): JSX.Element {
  // As on Luck: this page waits for week 1 elsewhere, so such a league has no matchups.
  if (props.platform === "sleeper" && !props.card.luck)
    return <Stale message={`${NO_MATCHUPS_START}, so there are no games to replay.`} />;
  // Only a swap between two teams can be undone, so a trade of three has nothing to wait for.
  if (props.card.moves.some((move) => move.kind === "trade" && move.sides.length === 2)) {
    return (
      <Empty heading="No games to replay yet">
        This page needs a played week of head-to-head games.
        {props.platform === "espn" &&
          " Open your league on ESPN with the extension, then come back."}
      </Empty>
    );
  }
  const none = !props.card.moves.some((move) => move.kind === "trade");
  const closed = props.card.tradesClosed === true;
  return (
    <Empty heading="Nothing to undo yet">
      This page replays the season without your league's trades.
      {closed && none
        ? " There were none this season."
        : " It opens with the first one that swaps players between two teams."}
    </Empty>
  );
}

/** The page while there is no graded card: loading, a key to enter, or why not. */
function NoCard(props: {
  readonly loaded: Exclude<LoadedCard, { kind: "ok" }> | null;
  readonly page: TransactionsProps["as"];
  readonly onRetry: () => void;
}): JSX.Element {
  const { loaded } = props;
  // The page's own name, from its row, so no page speaks in another's words (#2980).
  const what = String(WHAT[props.page ?? "moves"]);
  if (loaded === null) return <Loading>{`Reading ${what}…`}</Loading>;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind === "stale") {
    return loaded.waiting === true ? (
      <BeforeWeekOne page={props.page ?? "moves"} message={loaded.message} />
    ) : (
      <Stale message={loaded.message} />
    );
  }
  return <Problem page what={what} message={loaded.message} onRetry={props.onRetry} />;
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

function CardView(props: {
  readonly card: TransactionCard;
  readonly lately: JSX.Element | null;
}): JSX.Element {
  const { card } = props;
  const names = card.teamNames;
  const trades = card.moves.filter((m) => m.kind === "trade");
  // A move that only dropped a player is not a pickup.
  const pickups = card.moves.filter(
    (m) => m.kind !== "trade" && (m.sides[0]?.gets.length ?? 0) > 0,
  );
  const best = [...pickups].sort((a, b) => b.swing - a.swing);
  const ungraded = card.ungradedTrades ?? 0;
  if (trades.length + pickups.length + ungraded === 0) {
    return (
      <div class="otl-page">
        {props.lately}
        <Empty heading="Nothing to grade yet">
          This page grades your league's trades and pickups. It opens with the first one.
        </Empty>
      </div>
    );
  }
  const noTrades = trades.length + ungraded === 0;
  return (
    <div class="otl-page">
      {props.lately}
      <Highlights card={card} />
      {!noTrades && <TradesSection card={card} trades={trades} />}
      <Pickups moves={best} names={names} />
      <Graphs card={card} />
      <TeamsTable card={card} />
      {noTrades && <p class="otl-note">No trades to grade yet.</p>}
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

/** On a phone the two charts wait under one line: the table after them has every number. */
function Graphs(props: { readonly card: TransactionCard }): JSX.Element | null {
  const wide = useTwoColumns();
  if (props.card.teams.length === 0) return null;
  if (wide) return <Charts card={props.card} />;
  return (
    <details class="ots-card otl-foldcard">
      <summary>Charts: every team, week by week</summary>
      <Charts card={props.card} folded />
    </details>
  );
}

function TradesSection(props: {
  readonly card: TransactionCard;
  readonly trades: readonly CardMoveOut[];
}): JSX.Element {
  const { card, trades } = props;
  // Whole rows on a laptop, where they stand two across.
  const first = useTwoColumns() ? 4 : 3;
  return (
    <section class="ots-card" aria-labelledby="otl-trades-title">
      <h2 id="otl-trades-title" data-page-heading>
        Trades, biggest gap first
      </h2>
      {trades.length > 0 && (
        <p class="otl-note otl-trades-note">
          Points each team gained over the weeks after the trade.
        </p>
      )}
      {trades.length === 0 ? (
        <p>No completed trades yet.</p>
      ) : (
        <ShowAll items={trades} what="trades" first={first}>
          {(shown) => (
            <ol class="otl-teams otl-trades ots-list2">
              {shown.map((move, index) => (
                <TradeItem key={index} move={move} names={card.teamNames} />
              ))}
            </ol>
          )}
        </ShowAll>
      )}
      <Ungraded count={card.ungradedTrades ?? 0} />
      <More label="How trades are graded">
        <p class="otl-note">
          Graded on {plural(card.weeksGraded, "played week")}. A trade is judged by the starting
          lineup a manager could have set, with the trade against the same roster without it:
          starters are picked by their average over the weeks they played this season, then paid
          what they really scored that week. A bench player's one huge week doesn't count for a
          lineup nobody would have set, and the roster without the trade is cut to the real roster's
          size. Three bad players for one star still favors the star's team. Open spots count as a
          free pickup.
        </p>
      </More>
    </section>
  );
}

/** Completed trades the card could not grade: picks or money only, or three teams. */
function Ungraded(props: { readonly count: number }): JSX.Element | null {
  const { count } = props;
  if (count <= 0) return null;
  const [trades, has] = count === 1 ? ["trade was", "it has"] : ["trades were", "they have"];
  return (
    <p class="otl-note">
      {`${count} more ${trades} for draft picks or waiver money only, or between three or more teams, so ${has} no grade.`}
    </p>
  );
}

/** What a pickup was worth: green or red, and a quiet 0 for one who added nothing. */
function Gain(props: { readonly points: number }): JSX.Element {
  if (Math.abs(props.points) < 0.05) return <Figure tone="none">0</Figure>;
  return <Figure tone={toneOf(props.points)}>{points(props.points)} pts</Figure>;
}

function Pickups(props: {
  readonly moves: readonly CardMoveOut[];
  readonly names: Names;
}): JSX.Element {
  const { moves: best, names } = props;
  const first = useTwoColumns() ? 8 : 4;
  return (
    <section class="ots-card" aria-labelledby="otl-pickups-title">
      <h2 id="otl-pickups-title" data-page-heading>
        Best waiver and free-agent pickups
      </h2>
      {best.length === 0 ? (
        <p>No pickups yet.</p>
      ) : (
        <ShowAll items={best} what="pickups" first={first}>
          {(shown) => (
            <ol class="otl-teams ots-list2">
              {shown.map((move, index) => {
                const side = move.sides[0] as CardMoveOut["sides"][number];
                return (
                  <li key={index} class="otl-pickup ot-taps">
                    <Faces names={side.gets} players={side.getsPlayers} />
                    <div class="otl-team-words">
                      <strong class="otl-team-name">{side.gets.join(", ")}</strong>
                      <span class="otl-team-sub">
                        {teamLabel(names, side.team)} · week {move.week}
                        {side.gives.length > 0 && (
                          <>
                            {" · dropped "}
                            {withNames(side.gives.join(", "), side.givesPlayers ?? [])}
                          </>
                        )}
                      </span>
                    </div>
                    <Gain points={move.swing} />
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
      <div class="otl-scroll">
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
      </div>
      <p class="otl-note">Points of starting lineup, over the weeks after each move.</p>
    </section>
  );
}

function Highlights(props: { readonly card: TransactionCard }): JSX.Element | null {
  const { card } = props;
  const names = card.teamNames;
  // On a phone the biggest gap is the very next thing: the first trade of the list.
  const wide = useTwoColumns();
  const { bestTrader, worstTrader, bestPickup, biggestTrade } = leaderboard(card);
  // A heading with no tile under it is no card: a phone shows no tile for the biggest gap.
  const gap = wide ? biggestTrade : null;
  if ([bestTrader, worstTrader, bestPickup, gap].every((one) => one === null)) return null;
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
              picture={<TeamTap team={at.team} name={teamLabel(names, at.team)} />}
              under="pts from trades"
              value={points(at.points)}
              tone={toneOf(at.points)}
            />
          ),
        )}
        {bestPickup !== null && <PickupTile pick={bestPickup} names={names} />}
        {gap !== null && <GapTile move={gap} names={names} />}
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
    <li class="ot-taps">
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
      title={side.gets.join(", ")}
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
  // Never a trade with picks or money, or an even one: `leaderboard` leaves those out.
  const winner = move.winner;
  return (
    <Tile
      kicker="Biggest trade gap"
      title={winner === null ? "Even trade" : `${teamLabel(names, winner)} won`}
      picture={winner === null ? null : <TeamTap team={winner} name={teamLabel(names, winner)} />}
      sub={`Week ${move.week}`}
      value={points(Math.abs(move.swing))}
      under="pts gap"
      tone="flat"
    />
  );
}

/** Who one team got, and what that was worth to it. What it gave up stands across from it. */
function SideColumn(props: {
  readonly side: CardMoveOut["sides"][number];
  readonly names: Names;
  /** What a side that got no player got instead. */
  readonly instead: string;
  /** The trade has no grade, so no points either. */
  readonly ungraded: boolean;
  /** About even: its points take no color. */
  readonly flat: boolean;
}): JSX.Element {
  const { side, names, instead } = props;
  return (
    <div class="otl-side">
      {side.gets.length === 0 ? (
        <p class="otl-gave">{capital(instead)}</p>
      ) : (
        <ul class="otl-players">
          {side.gets.map((name, i) => (
            <li key={`${name}-${i}`} class="ot-taps">
              <Face name={name} player={side.getsPlayers?.[i]} />
              <span>{name}</span>
            </li>
          ))}
        </ul>
      )}
      <p class="otl-side-foot">
        <span class="otl-team-sub">to {teamLabel(names, side.team)}</span>{" "}
        {!props.ungraded && (
          <Figure tone={props.flat ? "flat" : toneOf(side.gain)}>{points(side.gain)} pts</Figure>
        )}
      </p>
    </div>
  );
}

/** A trade of nobody we rate, in a league that starts individual defenders. */
const UNGRADED = "Not graded: only defenders changed teams";

/** Said under a trade that moved players we rate and players we don't. */
const noWinner = (leftOut: readonly string[]): string =>
  `We don't rate ${listed(leftOut)}, so this trade has no winner.`;
function capital(words: string): string {
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function TradeItem(props: { readonly move: CardMoveOut; readonly names: Names }): JSX.Element {
  const { move, names } = props;
  const extras = extrasWords(move);
  const even = aboutEven(move);
  const winner = hasExtras(move) ? null : move.winner;
  const ungraded = move.unrated === true;
  const half = halfRated(move);
  const gap = Math.abs(move.swing).toFixed(1);
  const title = even
    ? `About even so far (${gap} points)`
    : winner === null
      ? "Even trade"
      : `${teamLabel(names, winner)} won by ${gap} pts`;
  return (
    <li class="otl-trade">
      <div class="otl-trade-head">
        <strong class="otl-trade-title">
          {ungraded ? UNGRADED : half ? "Not graded" : extras === "" ? title : "Trade"}
        </strong>{" "}
        <span class="otl-team-sub">Week {move.week}</span>
      </div>
      {half && <p class="otl-note">{noWinner(move.leftOut ?? [])}</p>}
      <div class="otl-sides">
        {move.sides.map((side) => (
          <SideColumn
            key={side.team}
            side={side}
            names={names}
            instead={nothingBut(move)}
            // A side that got a player we don't rate has no figure: it would count him as 0.
            ungraded={ungraded || side.gets.some((name) => move.leftOut?.includes(name))}
            flat={even}
          />
        ))}
      </div>
      {extras !== "" && <p class="otl-note">{`Also traded, but not in the points: ${extras}.`}</p>}
    </li>
  );
}
