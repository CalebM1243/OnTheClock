/**
 * One fantasy team's view, in the player view's frame: a sheet from the bottom of a phone,
 * a panel at the right of a laptop. It shows what other pages already say of the team:
 * its record, this week, its players, its season, its moves and your record against it.
 * Each part loads by itself; one that fails or doesn't fit the league is left out. It
 * works out nothing of its own. Loaded with `import()` by TeamTap.tsx.
 */
import type { ComponentChildren, JSX } from "preact";
import { useContext, useLayoutEffect, useRef } from "preact/hooks";

import type {
  CardMoveOut,
  LineupOut,
  RivalriesOut,
  TeamScoreOut,
  TransactionCard,
  WeekStory,
} from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { mateLeague } from "../mates/load";
import { MateNote } from "../mates/MateNote";
import { MATES_CSS } from "../mates/styles";
import { useMates } from "../mates/use-mates";
import { SHEET_CSS } from "../player/styles";
import { TapName } from "../player/Tap";
import { wishCompareTeam, wishTradeTeam } from "../player/trade-wish";
import { Icon } from "../site/Icon";
import { showDialog, type Slide, useOverPage, useSlide } from "../site/over-page";
import { TeamDisc } from "../site/TeamDisc";
import { extrasWords } from "./insights";
import { OnlyPages } from "./limit";
import { chosenLeague, loadRivalries, loadTransactions } from "./load";
import { record } from "./Luck";
import { meta } from "./more-meta";
import { teamLabel } from "./names";
import { recordText, versus, type VersusRow } from "./rivalry";
import { type NextGame, nextGames, type SeasonGame, seasonGames } from "./season-games";
import { standingsOrder } from "./live-standings";
import { loadStory } from "./story-load";
import { useAnswer } from "./team-answers";
import { TeamRoster, type Rosters } from "./TeamRoster";
import type { Leave, TeamPlaceProps } from "./TeamTap";
import { TEAM_CSS } from "./team-sheet.styles";
import { LOAD_TIMEOUT_MS } from "./load";
import { loadTradeLeague } from "./trade-load";
import { useWeekLineup } from "./use-week-lineup";

export interface TeamSheetProps extends TeamPlaceProps {
  readonly team: number;
  readonly name: string;
  readonly from: HTMLElement;
  readonly leagueId: string;
  /** The answers already asked for, shared between the teams opened on this page. */
  readonly answers: Map<string, Promise<unknown>>;
  readonly leave: { current: Leave | null };
  readonly onClose: () => void;
}

/** What the parts read: the season card, this week, the newest recap, the head-to-heads. */
function useTeamData(props: TeamSheetProps) {
  const { fetch, serverUrl, token, platform, leagueId, storage, now, answers } = props;
  const username = chosenLeague(storage, platform)?.username ?? "";
  const of = (what: string): string =>
    [what, serverUrl, token, platform, leagueId, username].join("\u0000");
  const card = useAnswer(answers, of("card"), () =>
    loadTransactions(fetch, serverUrl, token, platform, leagueId, username || undefined),
  );
  const story = useAnswer(answers, of("story"), () =>
    loadStory(fetch, serverUrl, token, platform, leagueId, null, username),
  );
  const rivalries = useAnswer(answers, of("rivalries"), () =>
    loadRivalries(fetch, serverUrl, token, platform, leagueId, undefined, username || undefined),
  );
  const rosters = useAnswer(answers, of("rosters"), () =>
    loadTradeLeague(
      fetch,
      serverUrl,
      token,
      platform,
      leagueId,
      username || null,
      LOAD_TIMEOUT_MS,
      true,
    ),
  );
  const asking = { fetch, serverUrl, token, platform, leagueId, username };
  const week = useWeekLineup(asking, { storage, now }, true);
  return {
    card: card.got?.kind === "ok" ? card.got.card : null,
    story: story.got?.kind === "ok" ? story.got.story : null,
    rivalries: rivalries.got?.kind === "ok" ? rivalries.got.rivalries : null,
    lineup: week.loaded?.kind === "ok" ? week.loaded.lineup : null,
    rosters: { loaded: rosters.got, ask: rosters.again } satisfies Rosters,
  };
}

type Data = ReturnType<typeof useTeamData>;

function Part(props: { readonly title: string; readonly children: ComponentChildren }) {
  return (
    <section class="otm-part" aria-label={props.title}>
      <h3>{props.title}</h3>
      {props.children}
    </section>
  );
}

const one = (value: number): string =>
  value.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

/** "4-1 · 2nd of 12", and its points; nothing before a game has been played. */
function Standing(props: { readonly card: TransactionCard | null; readonly team: number }) {
  const teams = props.card?.luck?.teams ?? [];
  const order = standingsOrder(teams);
  const at = order.findIndex((t) => t.team === props.team);
  const team = order[at];
  if (team === undefined) return null;
  return (
    <>
      <p class="otm-record">
        {record(team.wins, team.losses, team.ties)} · {ordinal(at + 1)} of {order.length}
      </p>
      <p class="otm-points">
        {one(team.pointsFor)} points for, {one(team.pointsAgainst)} against
      </p>
    </>
  );
}

interface WeekGame {
  readonly opponent: string;
  readonly points: number | null;
  readonly against: number | null;
}

/** This week's game of one team, from the lineup answer. */
export function weekGame(lineup: LineupOut, team: number): WeekGame | null {
  const id = String(team);
  const sides = (lineup.around?.games ?? []).flatMap(({ first, second }) => [
    [first, second] as const,
    [second, first] as const,
  ]);
  const found: readonly [TeamScoreOut, TeamScoreOut] | undefined = sides.find(
    ([side]) => side.teamId === id,
  );
  if (found !== undefined)
    return { opponent: found[1].name, points: found[0].points, against: found[1].points };
  if (lineup.teamId !== id || lineup.opponent === null) return null;
  const live = lineup.live?.known ? lineup.live : null;
  return {
    opponent: lineup.opponent,
    points: live?.points ?? null,
    against: live?.opponentPoints ?? null,
  };
}

function ThisWeek(props: { readonly data: Data; readonly team: number }) {
  const { lineup, story } = props.data;
  if (lineup === null || story?.guillotine === true) return null;
  const game = weekGame(lineup, props.team);
  if (game === null) return null;
  return (
    <Part title={`Week ${lineup.week}`}>
      <p class="otm-line">
        Plays {game.opponent}
        {game.points !== null && game.against !== null && (
          <strong>
            {" "}
            {one(game.points)}
            <span aria-hidden="true">–</span>
            <span class="ot-sr"> to </span>
            {one(game.against)}
          </strong>
        )}
      </p>
    </Part>
  );
}

/** The next game, unless "This week" above already says it. */
function gameAhead(
  story: WeekStory | null,
  lineup: LineupOut | null,
  team: number,
): NextGame | undefined {
  const next = nextGames(story).get(team);
  const told = lineup !== null && next?.week === lineup.week && weekGame(lineup, team) !== null;
  return told ? undefined : next;
}

const VERB = { W: "Beat", L: "Lost to", T: "Tied" } as const;

function Season(props: {
  readonly games: readonly SeasonGame[];
  readonly next: NextGame | undefined;
  readonly label: (team: number) => string;
}) {
  const { games, next, label } = props;
  if (games.length === 0 && next === undefined) return null;
  return (
    <Part title="Season">
      <ul class="otm-rows">
        {games.map((game) => (
          <li key={game.week}>
            <span class="otm-week">Week {game.week}</span>
            <span class="otm-what">
              <span data-result={game.result}>{VERB[game.result]}</span> {label(game.opponent)}
            </span>
            <span class="otm-score">
              {one(game.points)}
              <span aria-hidden="true">–</span>
              <span class="ot-sr"> to </span>
              {one(game.against)}
            </span>
          </li>
        ))}
        {next !== undefined && (
          <li>
            <span class="otm-week">Week {next.week}</span>
            <span class="otm-what">Plays {label(next.opponent)}</span>
            <span class="otm-score">next</span>
          </li>
        )}
      </ul>
    </Part>
  );
}

/** Its trades, then its last five pickups, newest first. */
export function teamMoves(moves: readonly CardMoveOut[], team: number): CardMoveOut[] {
  const own = moves
    .filter((move) => move.sides.some((side) => side.team === team))
    .sort((a, b) => b.week - a.week);
  return [
    ...own.filter((move) => move.kind === "trade"),
    ...own.filter((move) => move.kind !== "trade").slice(0, 5),
  ];
}

/** "Got A, B", each name opening its player. */
function Names(props: {
  readonly verb: string;
  readonly players: CardMoveOut["sides"][number]["getsPlayers"];
}) {
  if (props.players.length === 0) return null;
  return (
    <span>
      {props.verb}{" "}
      {props.players.map((player, at) => (
        <>
          {at > 0 && ", "}
          <TapName key={player.playerId} player={player} />
        </>
      ))}
      .{" "}
    </span>
  );
}

function Moves(props: { readonly card: TransactionCard | null; readonly team: number }) {
  const moves = teamMoves(props.card?.moves ?? [], props.team);
  if (moves.length === 0) return null;
  return (
    <Part title="Moves">
      <ul class="otm-rows">
        {moves.map((move, at) => {
          const side = move.sides.find((s) => s.team === props.team) as (typeof move.sides)[0];
          const extras = extrasWords(move);
          return (
            <li key={at}>
              <span class="otm-week">Week {move.week}</span>
              <span class="otm-what">
                {move.kind === "trade" && <strong>Trade. </strong>}
                <Names verb={move.kind === "trade" ? "Got" : "Added"} players={side.getsPlayers} />
                <Names
                  verb={move.kind === "trade" ? "Gave" : "Dropped"}
                  players={side.givesPlayers}
                />
                {extras !== "" && <span>With {extras}.</span>}
              </span>
            </li>
          );
        })}
      </ul>
    </Part>
  );
}

/** Your record against it, where you have played. */
function againstRow(
  rivalries: RivalriesOut | null,
  mine: number | null,
  team: number,
): VersusRow | null {
  if (rivalries === null || mine === null) return null;
  return versus(rivalries.pairs, mine).find((row) => row.opponent === team) ?? null;
}

function Against(props: { readonly row: VersusRow | null }) {
  const { row } = props;
  if (row === null) return null;
  const run = Math.abs(row.streak);
  return (
    <Part title="Against you">
      <p class="otm-line">
        You are <strong>{recordText(row)}</strong> against them, {one(row.pointsFor)} points to{" "}
        {one(row.pointsAgainst)}.
        {run > 1 && ` You have ${row.streak > 0 ? "won" : "lost"} the last ${run}.`}
      </p>
    </Part>
  );
}

/** The person's own note on the manager (#3047), once it is read. `known`: what tells which
 * team is theirs; until one of them is here this could be it. */
function OwnNote(props: {
  readonly place: TeamSheetProps;
  readonly yours: boolean;
  readonly known: readonly unknown[];
}) {
  const { place } = props;
  // The sample league has nobody to write about, and nowhere to keep it.
  const sample = useContext(OnlyPages) !== null;
  const on = !sample && !props.yours && props.known.some((one) => one !== null);
  const { fetch, serverUrl, token, platform, leagueId, team, name } = place;
  const server = { fetch: fetch, serverUrl, token };
  const mates = useMates(server, on ? mateLeague(platform, leagueId) : null);
  return <MateNote managerId={String(team)} name={name} mates={mates} title="h3" />;
}

/** Ways on: your lineup from your own team, else a trade with it, how it drafts and the two
 * side by side. */
function Ways(props: {
  readonly place: TeamSheetProps;
  readonly yours: boolean;
  readonly guillotine: boolean;
  /** They say when the season is over: no lineup to set and no trade to start. */
  readonly rosters: Rosters;
  readonly close: (next?: () => void) => void;
}) {
  const { place, yours, close } = props;
  const go = (id: string) => () => close(() => place.onOpenTab(id));
  const { loaded } = props.rosters;
  const over = loaded?.kind === "ok" && typeof loaded.league.over === "string";
  const trade = (): void => {
    wishTradeTeam(String(place.team));
    go("trade")();
  };
  const compare = (): void => {
    wishCompareTeam(place.team);
    go(meta("compare").id)();
  };
  const ways: (readonly [string, () => void] | false)[] = yours
    ? [place.view !== "lineup" && !over && (["See your lineup", go("lineup")] as const)]
    : [
        place.view !== "trade" &&
          !props.guillotine &&
          !over &&
          (["Trade with this team", trade] as const),
        place.view !== "managers" && (["How they draft", go("managers")] as const),
        place.view !== meta("compare").id &&
          !props.guillotine &&
          (["Compare with mine", compare] as const),
      ];
  const shown = ways.filter((way) => way !== false);
  if (place.platform === "yahoo" || shown.length === 0) return null;
  return (
    <div class="otv-actions">
      {shown.map(([label, run]) => (
        <button key={label} type="button" class="ot-btn" onClick={run}>
          {label}
        </button>
      ))}
    </div>
  );
}

/** The week a guillotine league dropped it, if it has. */
const outWeek = (story: WeekStory | null, team: number): number | null =>
  // An older server's recap has no `finishes`.
  story?.finishes?.find((finish) => finish.team === team)?.outWeek ?? null;

function Head(props: {
  readonly place: TeamSheetProps;
  readonly yours: boolean;
  readonly out: number | null;
  readonly card: TransactionCard | null;
  readonly slide: Slide;
  readonly onClose: () => void;
}) {
  const { team, name } = props.place;
  return (
    <div class="otm-head" {...props.slide}>
      <span class="otv-grab" aria-hidden="true" />
      <TeamDisc team={team} name={name} mine={props.yours} size="l" />
      <div class="otm-who">
        <h2 id="otm-name" tabIndex={-1}>
          {name}
        </h2>
        {props.yours && <p class="otm-yours">Your team</p>}
        {props.out !== null && <p class="otm-yours">Out in week {props.out}</p>}
        <Standing card={props.card} team={team} />
      </div>
      <button type="button" class="otv-close" aria-label="Close" onClick={props.onClose}>
        <Icon name="x" />
      </button>
    </div>
  );
}

function useSheet(props: TeamSheetProps) {
  const over = useOverPage({
    tabHistory: props.tabHistory,
    from: props.from,
    onClose: props.onClose,
    show: (dialog) => {
      showDialog(dialog);
      const menu = document.querySelector(".ots-header")?.getBoundingClientRect().bottom ?? 0;
      dialog?.style.setProperty("--otv-top", `${Math.max(0, Math.round(menu))}px`);
    },
  });
  const close = useRef(over.close);
  close.current = over.close;
  // For as long as the view is up, however it goes (Back, a swipe, another tab).
  useLayoutEffect(() => {
    props.leave.current = (next) => close.current(next);
    return () => {
      props.leave.current = null;
    };
  }, []);
  return over;
}

export function TeamSheet(props: TeamSheetProps): JSX.Element {
  const { team } = props;
  const { box, close } = useSheet(props);
  const slide = useSlide(box, () => close());
  const data = useTeamData(props);
  const { card, story, lineup } = data;
  const mine = card?.mine ?? data.rivalries?.myTeam ?? story?.mine ?? null;
  const yours = mine === team || lineup?.teamId === String(team);
  const out = outWeek(story, team);
  const label = (id: number): string => teamLabel(card?.teamNames ?? {}, id);
  const done = (): void => close();
  return (
    <dialog
      ref={box}
      class="otv otm"
      aria-labelledby="otm-name"
      onCancel={(event) => {
        event.preventDefault();
        done();
      }}
      onClick={(event) => {
        if (event.target === box.current) done();
      }}
    >
      <style>{SHEET_CSS + TEAM_CSS + MATES_CSS}</style>
      <Head place={props} yours={yours} out={out} card={card} slide={slide} onClose={done} />
      <div class="otv-body">
        <ThisWeek data={data} team={team} />
        <Part title="Players">
          <TeamRoster team={team} name={props.name} rosters={data.rosters} />
        </Part>
        <Season
          games={seasonGames(card?.regret).get(team) ?? []}
          next={out === null ? gameAhead(story, lineup, team) : undefined}
          label={label}
        />
        <Moves card={card} team={team} />
        <Against row={yours ? null : againstRow(data.rivalries, mine, team)} />
        <OwnNote place={props} yours={yours} known={[mine, lineup]} />
        <Ways
          place={props}
          yours={yours}
          guillotine={story?.guillotine === true}
          rosters={data.rosters}
          close={close}
        />
      </div>
    </dialog>
  );
}
