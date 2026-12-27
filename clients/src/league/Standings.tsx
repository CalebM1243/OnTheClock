/**
 * The standings: every team's record, with its points for and against, in the order of the
 * race. The records are the ones the Luck page reads (the platform's own standings where
 * they differ from its weekly scores). It works nothing out but the order and games behind.
 */
import type { ComponentChildren, JSX } from "preact";
import { useState } from "preact/hooks";

import type { LineupOut, LuckOut, LuckTeamOut, RegretOut } from "../core/api.gen";
import { asOfWords } from "./AroundLeague";
import { Freshness } from "./keep-current";
import { canHold, type Held, liveStandings, standingsOrder, USUAL_WEEKS } from "./live-standings";
import { stageOf } from "./MatchupCard";
import { useWeekLineup } from "./use-week-lineup";
import type { TabProps } from "./types";
import { NO_LUCK, NO_LUCK_SLEEPER, record } from "./Luck";
import { ordinal } from "../core/ordinal";
import { formWords, type NextGame, type SeasonGame, seasonGames } from "./season-games";
import { useNextGames } from "./use-next-games";
import { Icon } from "../site/Icon";
import { Stale } from "./Stale";
import { type RosterAsking, type Rosters, TeamRoster, useRosters } from "./TeamRoster";
import { Figure, TeamRow } from "./TeamRow";

export { standingsOrder };

type Label = (team: number) => string;

/** How many games a team is behind another: half the gap in wins plus the gap in losses. */
export function gamesBehind(team: LuckTeamOut, leader: LuckTeamOut): number {
  return (leader.wins - team.wins + (team.losses - leader.losses)) / 2;
}

const behindWords = (games: number): string =>
  games <= 0 ? "level with first" : `${games} ${games === 1 ? "game" : "games"} behind`;

/** The same under a record, where there is room for a word or two. */
const backWords = (games: number): string => (games <= 0 ? "level" : `${games} back`);

const points = (value: number): string =>
  value.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

interface PanelProps {
  readonly luck: LuckOut | null | undefined;
  readonly label: Label;
  readonly platform?: "sleeper" | "espn" | "yahoo";
  readonly mine?: number | null | undefined;
  /** How many teams make the playoffs, where the answer says. */
  readonly playoffTeams?: number | null | undefined;
  /** How to ask for the league's rosters; without it a team's row does not open. */
  readonly asking?: RosterAsking | undefined;
  /** The card's lineup figures, which hold every week's scores and opponents. */
  readonly regret?: RegretOut | null | undefined;
  /** This week as it stands, where its scores can be added (live-standings.ts). */
  readonly week?: Week | null | undefined;
}

/** What "If scores hold" is worked out from. */
export interface Week {
  readonly lineup: LineupOut;
  readonly regularWeeks: number;
  readonly now: number;
  /** A line about the read itself: that it failed, or is being checked. */
  readonly notice?: JSX.Element;
}

/** The Standings page with this week's scores, from the lineup answer. */
export function LiveStandingsPanel(
  props: Omit<PanelProps, "week" | "asking"> & {
    readonly asking: RosterAsking;
    readonly page: Pick<TabProps, "storage" | "now">;
    readonly regularWeeks: number | undefined;
  },
): JSX.Element {
  const { luck, asking, page } = props;
  const regularWeeks = props.regularWeeks ?? USUAL_WEEKS;
  const next = luck && luck.weeks.length > 0 ? Math.max(...luck.weeks) + 1 : null;
  const read = useWeekLineup(
    asking,
    page,
    !!luck && next !== null && canHold(luck, next, regularWeeks),
  );
  const week =
    read.loaded?.kind === "ok"
      ? {
          lineup: read.loaded.lineup,
          regularWeeks,
          now: page.now(),
          notice: <Freshness read={read} what="newer scores" />,
        }
      : null;
  return <StandingsPanel {...props} week={week} />;
}

/** Whether starters in this week's games still have some of them to play. */
const gamesOn = (lineup: LineupOut): boolean =>
  stageOf(lineup) === "live" ||
  (lineup.around?.games ?? []).some(({ first, second }) => first.left !== 0 || second.left !== 0);

type View = "now" | "held";

/** Which view is up: the one tapped, else the one the page opened on, which the last game
 * ending does not change under the reader. */
function useView(week: Week | null | undefined, held: Held | null): [View, (v: View) => void] {
  const [chosen, setChosen] = useState<View | null>(null);
  if (held === null || week === null || week === undefined) return ["now", setChosen];
  const view = chosen ?? (gamesOn(week.lineup) ? "held" : "now");
  if (chosen === null) setChosen(view);
  return [view, setChosen];
}

/** The teams as the chosen view lists them, and what "If scores hold" is made of. */
function useRace(luck: LuckOut | null | undefined, week: Week | null | undefined) {
  const some = luck !== null && luck !== undefined && luck.teams.length > 0;
  const held = some && week ? liveStandings(luck, week.lineup, week.regularWeeks) : null;
  const [view, setView] = useView(week, held);
  if (!some) return null;
  const now = standingsOrder(luck.teams);
  const shown = view === "held" ? held : null;
  return { luck, now, held, view, setView, shown, teams: shown?.teams ?? now };
}

export function StandingsPanel(props: PanelProps): JSX.Element {
  const { week } = props;
  const rosters = useRosters(props.asking);
  const next = useNextGames(props.asking);
  const race = useRace(props.luck, week);
  if (race === null)
    return <Stale message={props.platform === "sleeper" ? NO_LUCK_SLEEPER : NO_LUCK} />;
  const { luck, now, held, view, setView, shown, teams } = race;
  const own = teams.findIndex((team) => team.team === props.mine);
  const cut = props.playoffTeams ?? null;
  const games = seasonGames(props.regret);
  return (
    <div class="otl-page">
      {own !== -1 && (
        <Yours
          team={teams[own] as LuckTeamOut}
          place={own + 1}
          leader={teams[0] as LuckTeamOut}
          of={teams.length}
          held={shown !== null}
        >
          {held !== null && <HeldLine held={held} now={now} mine={props.mine as number} />}
        </Yours>
      )}
      <section class="ots-card" aria-labelledby="otl-stand-title">
        <h2 id="otl-stand-title" data-page-heading>
          {shown === null ? afterWords(luck.weeks.length) : `Week ${shown.week}, if scores hold`}
        </h2>
        {held !== null && week && <Switch view={view} onPick={setView} week={week} />}
        <p class="otl-stand-heads" data-opens={props.asking !== undefined} aria-hidden="true">
          <span>Points for</span>
          <span>Points against</span>
          <span>Record</span>
        </p>
        <Table
          {...props}
          teams={teams}
          moved={shown?.moved}
          twoViews={held !== null}
          rosters={rosters}
          games={games}
          next={next}
        />
        <Notes
          cut={cut !== null && cut < teams.length ? cut : null}
          opens={props.asking !== undefined}
          games={games.size > 0}
          median={luck.medianGame === true}
          held={shown !== null}
        />
      </section>
    </div>
  );
}

const afterWords = (weeks: number): string =>
  `Standings after ${weeks} ${weeks === 1 ? "week" : "weeks"}`;

/** Every team's row, in the order given. */
function Table(
  props: Pick<PanelProps, "label" | "mine" | "playoffTeams" | "asking"> & {
    readonly teams: readonly LuckTeamOut[];
    /** Places gained, in the view that moves teams. */
    readonly moved: Held["moved"] | undefined;
    /** There is a switch: rows are laid out so both views give a row one height. */
    readonly twoViews: boolean;
    readonly rosters: Rosters;
    readonly games: ReturnType<typeof seasonGames>;
    readonly next: ReturnType<typeof useNextGames>;
  },
): JSX.Element {
  const { teams, label, next } = props;
  const leader = teams[0] as LuckTeamOut;
  const cut = props.playoffTeams ?? null;
  const most = Math.max(...teams.map((team) => team.pointsFor), 1);
  return (
    <ol class="otl-teams otl-stand" data-views={props.twoViews ? "two" : undefined}>
      {teams.map((team, at) => (
        <Row
          key={team.team}
          team={team}
          place={at + 1}
          moved={props.moved?.get(team.team)}
          name={label(team.team)}
          mine={team.team === props.mine}
          behind={at === 0 ? "first" : backWords(gamesBehind(team, leader))}
          share={Math.max(0, team.pointsFor) / most}
          cut={cut !== null && at === cut - 1 && at < teams.length - 1}
          rosters={props.asking === undefined ? undefined : props.rosters}
          games={props.games.get(team.team) ?? NO_GAMES}
          next={next.games.get(team.team)}
          onOpen={next.ask}
          label={label}
        />
      ))}
    </ol>
  );
}

/** "Now" or "If scores hold", and how old an ESPN league's scores are. */
function Switch(props: {
  readonly view: View;
  readonly onPick: (view: View) => void;
  readonly week: Week;
}): JSX.Element {
  const asOf = props.week.lineup.around?.asOf ?? null;
  return (
    <div class="otl-stand-switch">
      <div class="ot-seg" role="group" aria-label="Which standings to show">
        {(["now", "held"] as const).map((view) => (
          <button
            key={view}
            type="button"
            aria-pressed={props.view === view}
            onClick={() => props.onPick(view)}
          >
            {view === "now" ? "Now" : "If scores hold"}
          </button>
        ))}
      </div>
      {asOf !== null && <p class="otl-note">{asOfWords(asOf, props.week.now)}</p>}
      {props.week.notice}
    </div>
  );
}

/** Your own place in one sentence: "If scores hold: 7-5, up from 6th to 4th." */
function HeldLine(props: {
  readonly held: Held;
  readonly now: readonly LuckTeamOut[];
  readonly mine: number;
}): JSX.Element {
  const at = props.held.teams.findIndex((team) => team.team === props.mine);
  const team = props.held.teams[at] as LuckTeamOut;
  const was = props.now.findIndex((t) => t.team === props.mine) + 1;
  const place =
    was === at + 1
      ? `still ${ordinal(was)}`
      : `${was > at + 1 ? "up" : "down"} from ${ordinal(was)} to ${ordinal(at + 1)}`;
  return (
    <p class="otl-stand-held">
      If scores hold: {record(team.wins, team.losses, team.ties)}, {place}.
    </p>
  );
}

function Notes(props: {
  /** The playoff places, where the line is drawn. */
  readonly cut: number | null;
  readonly opens: boolean;
  readonly games: boolean;
  readonly median: boolean;
  readonly held: boolean;
}): JSX.Element {
  return (
    <p class="otl-note">
      {props.held &&
        `"If scores hold" adds this week's scores, as they stand, to each team's record${
          props.median ? ", with its result against the league's median score" : ""
        }. No forecast is in it. `}
      {props.cut !== null && `The line is under the last of the ${props.cut} playoff places. `}
      {props.opens && `Tap a team to see its ${props.games ? "games and " : ""}players. `}
      {props.games && "The letters are its last five results, newest last. "}
      Ordered by record, then by points for; your league's own tiebreak may differ. "2 back" is two
      games behind first. The bar is a team's points for against the league's most.
    </p>
  );
}

/** Its place, with how far it moved under it where it did. */
function Place(props: { readonly place: number; readonly moved: number | undefined }): JSX.Element {
  return (
    <>
      {props.place}
      {!!props.moved && <Move moved={props.moved} />}
    </>
  );
}

/** How far a team moved. */
function Move(props: { readonly moved: number }): JSX.Element {
  const places = Math.abs(props.moved);
  const up = props.moved > 0;
  return (
    <span class="otl-stand-move" data-move={up ? "up" : "down"}>
      <span aria-hidden="true">
        {up ? "▲" : "▼"}
        {places}
      </span>
      <span class="otl-sr">
        {" "}
        {up ? "up" : "down"} {places} {places === 1 ? "place" : "places"}
      </span>
    </span>
  );
}

const NO_GAMES: readonly SeasonGame[] = [];

/** The last five results as letters, newest last. */
function Form(props: { readonly games: readonly SeasonGame[] }): JSX.Element | null {
  const last = props.games.slice(-5);
  if (last.length === 0) return null;
  return (
    <span class="otl-stand-form" role="img" aria-label={formWords(last)}>
      {last.map((game) => (
        <span key={game.week} data-result={game.result} aria-hidden="true">
          {game.result}
        </span>
      ))}
    </span>
  );
}

const VERB = { W: "Beat", L: "Lost to", T: "Tied" } as const;

/** Every game so far: the week, who it was against and the score. */
function Games(props: {
  readonly games: readonly SeasonGame[];
  readonly next: NextGame | undefined;
  readonly name: string;
  readonly label: Label;
}): JSX.Element | null {
  const { next } = props;
  if (props.games.length === 0 && next === undefined) return null;
  return (
    <ul class="otl-stand-games" aria-label={`${props.name}'s games`}>
      {props.games.map((game) => (
        <li key={game.week}>
          <span class="otl-stand-week">Week {game.week}</span>
          <span class="otl-stand-who2">
            <span data-result={game.result}>{VERB[game.result]}</span> {props.label(game.opponent)}
          </span>
          <span class="otl-stand-score">
            {points(game.points)}
            <span aria-hidden="true">–</span>
            <span class="otl-sr"> to </span>
            {points(game.against)}
          </span>
        </li>
      ))}
      {next !== undefined && (
        <li data-next>
          <span class="otl-stand-week">Week {next.week}</span>
          <span class="otl-stand-who2">Plays {props.label(next.opponent)}</span>
          <span class="otl-stand-score">next</span>
        </li>
      )}
    </ul>
  );
}

/** One team's line; with rosters to ask for, a button that opens its players under it. */
function Row(props: {
  readonly team: LuckTeamOut;
  readonly place: number;
  /** Places gained if the scores hold; none in the standings as they are. */
  readonly moved?: number | undefined;
  readonly name: string;
  readonly mine: boolean;
  readonly behind: string;
  /** Its points for, as a share of the league's most. */
  readonly share: number;
  readonly cut: boolean;
  readonly rosters: Rosters | undefined;
  readonly games: readonly SeasonGame[];
  readonly next: NextGame | undefined;
  /** Called when the row is opened, to read what only an opened row shows. */
  readonly onOpen: () => void;
  readonly label: Label;
}): JSX.Element {
  const { team, name, rosters } = props;
  const [open, setOpen] = useState(false);
  const line = (
    <TeamRow
      team={team.team}
      name={name}
      mine={props.mine}
      place={<Place place={props.place} moved={props.moved} />}
      right={
        <span class="otl-stand-cols">
          {/* A laptop has room for the points in columns of their own. */}
          <span class="otl-stand-wide">
            {points(team.pointsFor)}
            <span class="otl-sr"> points for, </span>
          </span>
          <span class="otl-stand-wide">
            {points(team.pointsAgainst)}
            <span class="otl-sr"> against, </span>
          </span>
          <Figure under={props.behind}>{record(team.wins, team.losses, team.ties)}</Figure>
        </span>
      }
    >
      <span class="otl-meter" data-mine={props.mine ? "" : undefined}>
        <span style={{ width: `${props.share * 100}%` }} />
      </span>
      <span class="otl-team-sub otl-stand-sub">
        <span class="otl-stand-pts">
          <span>{points(team.pointsFor)} for</span>{" "}
          <span>{points(team.pointsAgainst)} against</span>
        </span>
        <Form games={props.games} />
      </span>
    </TeamRow>
  );
  if (rosters === undefined) return <li data-cut={props.cut}>{line}</li>;
  const toggle = (): void => {
    if (!open) {
      rosters.ask();
      props.onOpen();
    }
    setOpen(!open);
  };
  return (
    <li data-cut={props.cut} data-opens>
      <button type="button" class="otl-stand-row" aria-expanded={open} onClick={toggle}>
        {line}
        <Icon name="chevron-right" size={16} />
      </button>
      {open && (
        <div class="otl-stand-roster">
          <Games games={props.games} next={props.next} name={name} label={props.label} />
          <div>
            <TeamRoster team={team.team} name={name} rosters={rosters} />
          </div>
        </div>
      )}
    </li>
  );
}

function Yours(props: {
  readonly team: LuckTeamOut;
  readonly place: number;
  readonly of: number;
  readonly leader: LuckTeamOut;
  /** The record and place are what they would be if this week's scores held. */
  readonly held: boolean;
  readonly children?: ComponentChildren;
}): JSX.Element {
  const { team, place, leader } = props;
  const games = gamesBehind(team, leader);
  return (
    <section class="ots-card otl-leadcard otl-stand-you" aria-labelledby="otl-stand-you">
      <h2 id="otl-stand-you">{props.held ? "Your place if scores hold" : "Your place"}</h2>
      <p class="otl-stand-place">
        <strong>{ordinal(place)}</strong> <span>of {props.of}</span>
      </p>
      <p class="otl-team-sub">
        {record(team.wins, team.losses, team.ties)}
        {place === 1 ? ", in first" : `, ${behindWords(games)}`} · {points(team.pointsFor)} points
        for
      </p>
      {props.children}
    </section>
  );
}
