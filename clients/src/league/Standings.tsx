/**
 * The standings: every team's record, with its points for and against, in the order of the
 * race. The records are the ones the Luck page reads (the platform's own standings where
 * they differ from its weekly scores). It works nothing out but the order and games behind.
 */
import type { ComponentChildren, JSX } from "preact";
import { useState } from "preact/hooks";

import type { LineupOut, LuckOut, LuckTeamOut, RegretOut } from "../core/api.gen";
import { asOfWords } from "./AroundLeague";
import {
  HowItEnded,
  myEnd,
  PlayoffsOn,
  type SeasonEnd,
  useLastStanding,
  useSeasonEnd,
} from "./HowItEnded";
import { ChatCopy } from "./ChatCopy";
import {
  ChanceTap,
  OwnChanceLine,
  type StandingChances,
  useStandingChances,
} from "./StandingChance";
import { type ChatFacts, standingsText } from "./chat-text";
import { Freshness } from "./keep-current";
import { canHold, type Held, liveStandings, standingsOrder, USUAL_WEEKS } from "./live-standings";
import { stageOf } from "./matchup-words";
import { useWeekLineup } from "./use-week-lineup";
import type { TabProps } from "./types";
import { NO_LUCK, NO_LUCK_SLEEPER, record } from "./Luck";
import { ordinal } from "../core/ordinal";
import { formWords, type SeasonGame, seasonGames } from "./season-games";
import { Stale } from "./Stale";
import type { RosterAsking } from "./TeamRoster";
import { Figure, TeamRow } from "./TeamRow";
import { useTwoColumns } from "./two-columns";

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
  /** The card's lineup figures, which hold every week's scores and opponents. */
  readonly regret?: RegretOut | null | undefined;
  /** This week as it stands, where its scores can be added (live-standings.ts). */
  readonly week?: Week | null | undefined;
  /** How the season ended, or that the playoffs are on (HowItEnded.tsx). */
  readonly end?: SeasonEnd | null | undefined;
  /** To Playoff odds: its bracket, and the chances' own page. */
  readonly onOdds?: (() => void) | undefined;
  /** Each team's chance of the playoffs (StandingChance.tsx). */
  readonly chances?: StandingChances | undefined;
  /** For "Copy for the chat"; without it there is no button. */
  readonly chat?: ChatFacts | undefined;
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
  props: Omit<PanelProps, "week"> & {
    readonly asking: RosterAsking;
    readonly page: Pick<TabProps, "storage" | "now" | "onOpenTab">;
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
  const end = useSeasonEnd(asking, luck ?? null, regularWeeks);
  const last = useLastStanding(asking, !luck);
  const chances = useStandingChances(asking, inRegularSeason(luck, regularWeeks));
  const open = page.onOpenTab;
  return (
    <>
      {last !== null && (
        <HowItEnded
          end={{ champion: last, out: new Map(), notes: [] }}
          label={props.label}
          mine={props.mine}
          guillotine
        />
      )}
      <StandingsPanel
        {...props}
        week={week}
        end={end}
        chances={chances}
        onOdds={open && (() => open("odds"))}
      />
    </>
  );
}

/** A finished week behind, and a regular-season week still ahead. */
const inRegularSeason = (luck: LuckOut | null | undefined, regularWeeks: number): boolean =>
  !!luck && luck.weeks.length > 0 && Math.max(...luck.weeks) < regularWeeks;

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
  const race = useRace(props.luck, week);
  if (race === null)
    return <Stale message={props.platform === "sleeper" ? NO_LUCK_SLEEPER : NO_LUCK} />;
  const { luck, now, held, shown, teams } = race;
  const own = teams.findIndex((team) => team.team === props.mine);
  const end = props.end ?? null;
  const chances = props.chances ?? null;
  const champion = end?.champion ?? null;
  const copy = props.chat && (
    <StandingsCopy
      chat={props.chat}
      teams={teams}
      after={luck.weeks.length}
      held={shown?.week}
      champion={champion}
    />
  );
  return (
    <div class="otl-page">
      {own !== -1 && (
        <Yours
          team={teams[own] as LuckTeamOut}
          place={own + 1}
          leader={teams[0] as LuckTeamOut}
          of={teams.length}
          held={shown !== null}
          ended={end === null ? null : myEnd(end, props.mine as number)}
        >
          {held !== null && <HeldLine held={held} now={now} mine={props.mine as number} />}
          <OwnChanceLine
            chances={chances}
            team={props.mine as number}
            held={shown !== null}
            onOdds={props.onOdds}
          />
          {copy}
        </Yours>
      )}
      {end !== null && champion !== null && (
        <HowItEnded end={{ ...end, champion }} label={props.label} mine={props.mine} />
      )}
      <RaceCard panel={props} race={race} end={end}>
        {own === -1 && copy}
      </RaceCard>
    </div>
  );
}

/** The table itself, under its heading. `children`: what goes at its foot. */
function RaceCard(props: {
  readonly panel: PanelProps;
  readonly race: NonNullable<ReturnType<typeof useRace>>;
  readonly end: SeasonEnd | null;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { panel, end } = props;
  const { luck, held, view, setView, shown, teams } = props.race;
  const { week } = panel;
  const cut = panel.playoffTeams ?? null;
  const games = seasonGames(panel.regret);
  const chances = panel.chances ?? null;
  const asOf = chances !== null && chances !== "wait" ? chances.week : null;
  return (
    <section class="ots-card" aria-labelledby="otl-stand-title">
      <h2 id="otl-stand-title" class="otl-once" data-page-heading>
        {shown !== null
          ? `Week ${shown.week}, if scores hold`
          : headingWords(luck.weeks.length, end !== null)}
      </h2>
      {end !== null && end.champion === null && <PlayoffsOn onBracket={panel.onOdds} />}
      {held !== null && week && <Switch view={view} onPick={setView} week={week} />}
      <Heads form={games.size > 0} chances={chances} held={shown !== null} />
      <Table {...panel} teams={teams} moved={shown?.moved} twoViews={held !== null} games={games} />
      <Notes
        cut={cut !== null && cut < teams.length ? cut : null}
        games={games.size > 0}
        median={luck.medianGame === true}
        held={shown !== null}
        chancesWeek={asOf}
      />
      {props.children}
    </section>
  );
}

/** The names of a laptop's columns. */
function Heads(props: {
  readonly form: boolean;
  readonly chances: StandingChances;
  /** "If scores hold": the chances are from before this week, so their heading says when. */
  readonly held: boolean;
}): JSX.Element {
  const { chances } = props;
  return (
    <p class="otl-stand-heads" aria-hidden="true">
      {props.form && <span class="otl-stand-last-head">Last five</span>}
      <span>Points for</span>
      <span>Points against</span>
      {chances !== null && (
        <span class="otl-stand-odds-head">
          {props.held && chances !== "wait" ? `Playoffs, after week ${chances.week}` : "Playoffs"}
        </span>
      )}
      <span>Record</span>
    </p>
  );
}

function StandingsCopy(props: {
  readonly chat: ChatFacts;
  readonly teams: readonly LuckTeamOut[];
  readonly after: number;
  readonly held: number | undefined;
  readonly champion: number | null;
}): JSX.Element {
  const { chat, teams, after, held, champion } = props;
  return (
    <ChatCopy
      tab="standings"
      league={chat.league}
      text={(head) =>
        standingsText(head, teams, chat.label, { after, held: held ?? null, champion })
      }
    />
  );
}

const headingWords = (weeks: number, playoffs: boolean): JSX.Element | string => {
  const words = `${weeks} ${weeks === 1 ? "week" : "weeks"}`;
  if (playoffs) return `Regular season, ${words}`;
  // An upright phone says "Standings" just above (league/styles.ts).
  return (
    <>
      <span class="otl-again">Standings </span>after {words}
    </>
  );
};

/** Every team's row, in the order given. */
function Table(
  props: Pick<PanelProps, "label" | "mine" | "playoffTeams" | "chances" | "onOdds"> & {
    readonly teams: readonly LuckTeamOut[];
    /** Places gained, in the view that moves teams. */
    readonly moved: Held["moved"] | undefined;
    /** There is a switch: rows are laid out so both views give a row one height. */
    readonly twoViews: boolean;
    readonly games: ReturnType<typeof seasonGames>;
  },
): JSX.Element {
  const { teams, label } = props;
  const leader = teams[0] as LuckTeamOut;
  const cut = props.playoffTeams ?? null;
  const most = Math.max(...teams.map((team) => team.pointsFor), 1);
  const chances = props.chances ?? null;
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
          games={props.games.get(team.team) ?? NO_GAMES}
          odds={chances !== null}
          chance={chances === "wait" ? undefined : chances?.of.get(team.team)}
          onOdds={props.onOdds}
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
  readonly games: boolean;
  readonly median: boolean;
  readonly held: boolean;
  /** The week the playoff chances beside the rows are after, where there are some. */
  readonly chancesWeek: number | null;
}): JSX.Element {
  const forecast =
    props.chancesWeek === null
      ? "No forecast is in it. "
      : `The playoff chances are a forecast from after week ${props.chancesWeek}, without these scores. `;
  return (
    <p class="otl-note">
      {props.held &&
        `"If scores hold" adds this week's scores, as they stand, to each team's record${
          props.median ? ", with its result against the league's median score" : ""
        }. ${forecast}`}
      {props.cut !== null && `The line is under the last of the ${props.cut} playoff places. `}
      Tap a team to see its players and season.{" "}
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

/** From here the results and points have columns of their own (standings.styles.ts). */
const LAPTOP = "(min-width: 900px)";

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

/** One team's line; its disc opens the team's view, the row is its touch area. */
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
  readonly games: readonly SeasonGame[];
  /** The rows carry playoff chances; `chance` is this one's, once read. */
  readonly odds: boolean;
  readonly chance: number | undefined;
  readonly onOdds: (() => void) | undefined;
}): JSX.Element {
  const { team, name } = props;
  const wide = useTwoColumns(LAPTOP);
  return (
    <li class="ot-taps" data-cut={props.cut}>
      <TeamRow
        team={team.team}
        name={name}
        mine={props.mine}
        opens
        place={<Place place={props.place} moved={props.moved} />}
        right={
          <span class="otl-stand-cols">
            {/* A laptop has room for the results and points in columns of their own. */}
            {wide && props.games.length > 0 && (
              <span class="otl-stand-wide otl-stand-last">
                <Form games={props.games} />
              </span>
            )}
            <span class="otl-stand-wide">
              {points(team.pointsFor)}
              <span class="otl-sr"> points for, </span>
            </span>
            <span class="otl-stand-wide">
              {points(team.pointsAgainst)}
              <span class="otl-sr"> against, </span>
            </span>
            {wide && props.odds && (
              <span class="otl-stand-wide otl-stand-odds">
                <ChanceTap chance={props.chance} onOdds={props.onOdds} />
              </span>
            )}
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
            {/* On a phone the chance takes the line's room; the team's view has both. */}
            {props.odds && !wide ? (
              <ChanceTap chance={props.chance} after=" playoffs" onOdds={props.onOdds} />
            ) : (
              <span>{points(team.pointsAgainst)} against</span>
            )}
          </span>
          {!wide && <Form games={props.games} />}
        </span>
      </TeamRow>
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
  /** How the playoffs ended for it, once they have. */
  readonly ended: string | null;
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
        {props.ended !== null
          ? `, ${ordinal(place)} in the regular season, ${props.ended}`
          : place === 1
            ? ", in first"
            : `, ${behindWords(games)}`}{" "}
        · {points(team.pointsFor)} points for
      </p>
      {props.children}
    </section>
  );
}
