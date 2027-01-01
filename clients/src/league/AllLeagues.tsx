/**
 * "Your leagues": every league of the person on one page (issue #1348), for people in two
 * or more. A card says how the week stands, the first thing to do and by when; a tap opens
 * that league's own This week. The leagues are read one at a time (all-leagues.ts), and the
 * cards change places once, when all are in, never while the person is using the page.
 */
import type { OverRosterOut } from "../core/api.gen";
import { tooMany } from "./OverRosterCard";
import { AgainButton } from "../site/AgainButton";
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { keptEspnLeague } from "../site/espn-names";
import { chooseLinked } from "./deep-link";
import { browserTabHistory } from "./tab-history";

import type { LineupOut } from "../core/api.gen";
import { PlayerOpener, Tap, type TapPlayer } from "../player/Tap";
import { Icon } from "../site/Icon";
import { PageTitle } from "../site/PageTitle";
import { Problem } from "../site/Problem";
import { useKnownProbe } from "../site/account-probe";
import { needsYahoo, YAHOO_AGAIN, YAHOO_CONNECT_PAGE } from "../site/problem-words";
import { TeamDisc } from "../site/TeamDisc";
import { aimWords, outcomeOf, outOf, SITES, teamsLeftText } from "./guillotine-week";
import {
  allMarked,
  allSet,
  BUSY_MS,
  inOrder,
  jobsOf,
  KEEP_MS,
  leagueKey,
  loadMyLeagues,
  renewedIn,
  loadWeek,
  MAX_READ,
  type LeagueWeek,
  type MyLeague,
  type MyLeagues,
  withLastWeek,
} from "./all-leagues";
import { lastShown, newsDay } from "./news-day";
import type { LastWeek } from "./last-week";
import { isOld } from "./age";
import { keepLeagues } from "../site/app-badge";
import { useLeagueBadges } from "./badge-jobs";
import { keptHeight, useOrder } from "./card-order";
import { Finished, forgetFinishes } from "./FinishedLeagues";
import { chance, RAIN_RETRY_MS } from "./lineup-words";
import { dayAndTime } from "./move-row";
import { StatusTag } from "../ui/StatusTag";
import {
  ageText,
  ESPN_REOPEN,
  loadChoice,
  type LeagueFetch,
  ESPN_CHOICE_KEY,
  loadPlatform,
  loadYahooChoice,
  type Platform,
} from "./load";
import { neverAnswered } from "./linked";
import { Loading } from "./Loading";
import { LeagueChooser, type ChooserProps } from "./LeagueChooser";
import { barChances, resultText, stageOf } from "./matchup-words";
import { ownName } from "./names";
import { NeedsKey } from "./NeedsKey";
import { Pic, PicturesFrom } from "./pics";
import { dueFirst, dueOf, oneDefense, withoutDone, type Job, type Work } from "./this-week";
import { marksOf } from "./marked-done";
import { allMarkedText, canMark, shownOf, whoseMarks } from "./marked";
import { yahooAsk } from "./yahoo-ask";
import { forgetYahooDates, useYahooDates } from "./yahoo-dates";
import type { TextStore } from "../dashboard/remembered";
import { part } from "../site/later";
import type { YourPlayersProps } from "./YourPlayers";
import type { EspnSetAllProps } from "./EspnSetAll";
import { keepDrafts } from "./draft-note";
import { LEAGUES_LABEL, myUsername, PLAYERS_LABEL, rememberCount } from "./league-count";

export { ALL_LEAGUES_CSS } from "./all-leagues.styles";
export { loadMyLeagues } from "./all-leagues";
export { yahooAsk } from "./yahoo-ask";
export { keepDrafts } from "./draft-note";

interface Kept {
  readonly week: LeagueWeek;
  readonly at: number;
}

/** "Your players" comes when it is opened: most visits to the list never ask. */
const yours = part(
  "your-players",
  () => import("./YourPlayers"),
  () => "", // its styles are the list's
);

function PlayersLater(props: YourPlayersProps): JSX.Element {
  const it = yours.useIt("your players");
  return it.here === null ? it.wait : <it.here.YourPlayers {...props} />;
}

/** What was read, kept while the site is open so Back shows it at once. */
const kept = new Map<string, Kept>();
const keptLists = new Map<string, MyLeagues>();

/** Read everything again: a tapped alert about several leagues (and tests). */
export function forgetWeeks(): void {
  kept.clear();
  keptLists.clear();
  forgetFinishes();
  forgetYahooDates();
  yours.ifLoaded()?.forgetBoth();
}

/** Comes only where two ESPN lineups could be set at once, and its switch is on. */
const setAll = part(
  "espnsetall",
  () => import("./EspnSetAll"),
  (it) => it.SET_ALL_CSS,
  <span />,
);

/** Brings that script: tests wait for it. */
export const loadSetAll = setAll.load;

function SetAllLater(props: {
  readonly page: AllLeaguesProps;
  readonly playing: readonly MyLeague[];
  readonly reading: Reading;
}): JSX.Element | null {
  const probe = useKnownProbe();
  const { page, reading } = props;
  const leagues = props.playing.flatMap(({ platform, leagueId, name }, i) => {
    const week = reading.weekOf(props.playing[i] as MyLeague);
    // A move marked done by hand may not be in the read yet: that league is set on its own page.
    if (platform !== "espn" || week?.kind !== "ok" || week.work.done.length > 0) return [];
    const { mine } = week.work;
    return mine !== null && mine.changes.length > 0 ? [{ leagueId, name, lineup: mine }] : [];
  });
  const came = useRef(false);
  came.current ||= leagues.length > 1;
  return probe?.espnLineup === true && came.current ? (
    <SetAll
      server={page}
      phone={probe.espnPhone === true}
      leagues={leagues}
      onEnd={(leagueId) =>
        props.playing
          .filter((league) => league.platform === "espn" && league.leagueId === leagueId)
          .forEach(reading.read)
      }
    />
  ) : null;
}

function SetAll(props: EspnSetAllProps): JSX.Element {
  const it = setAll.useIt("the button to set your lineups");
  return it.here === null ? it.wait : <it.here.EspnSetAll {...props} />;
}

interface Reading {
  readonly weekOf: (league: MyLeague) => LeagueWeek | null;
  readonly read: (league: MyLeague) => void;
}

/** Reads leagues one after another until it is stopped. One reader belongs to one stay on
 * the page: what an earlier one still had under way changes nothing any more. */
function startReader(
  load: (league: MyLeague) => Promise<LeagueWeek>,
  keep: (league: MyLeague, week: LeagueWeek) => void,
  /** What the cards can do without: read once none is waiting for its own reads. */
  more: (league: MyLeague, week: LeagueWeek) => Promise<void>,
) {
  const extras: [MyLeague, LeagueWeek][] = [];
  let telling = false;
  const tell = async (): Promise<void> => {
    if (telling) return;
    telling = true;
    for (let extra = extras.shift(); extra && !stopped; extra = extras.shift()) {
      await more(...extra);
    }
    telling = false;
  };
  const queue: MyLeague[] = [];
  const askedForRain = new Set<string>();
  const timers = new Set<ReturnType<typeof setTimeout>>();
  let stopped = false;
  let reading = false;
  const later = (ms: number, what: () => void): void => {
    const timer = setTimeout(() => {
      timers.delete(timer);
      what();
    }, ms);
    timers.add(timer);
  };
  /** The rain forecast was still being read: ask once more, as the league's own page does,
   * so the first job here is the first job there. */
  const rainToo = (league: MyLeague, week: LeagueWeek): void => {
    const pending = week.kind === "ok" && week.work.mine?.rainPending === true;
    if (!pending || askedForRain.has(leagueKey(league))) return;
    askedForRain.add(leagueKey(league));
    later(RAIN_RETRY_MS, () => add([league]));
  };
  const next = async (): Promise<void> => {
    if (reading) return;
    if (queue.length === 0) return void tell();
    reading = true;
    const league = queue[0] as MyLeague;
    const week = await load(league);
    if (stopped) return;
    keep(league, week);
    if (week.kind === "busy") {
      later(BUSY_MS, () => {
        reading = false;
        void next();
      });
      return;
    }
    queue.shift();
    rainToo(league, week);
    extras.push([league, week]);
    reading = false;
    void next();
  };
  const add = (more: readonly MyLeague[]): void => {
    const waiting = new Set(queue.map(leagueKey));
    queue.push(...more.filter((league) => !waiting.has(leagueKey(league))));
    void next();
  };
  const stop = (): void => {
    stopped = true;
    timers.forEach(clearTimeout);
  };
  return { add, stop };
}

/** The weeks of these leagues: at most ten are read by themselves, and what is older than
 * 5 minutes is read again when the page is looked at again. */
function useWeeks(props: AllLeaguesProps, leagues: readonly MyLeague[]): Reading {
  const { fetch, serverUrl, token, now } = props;
  const [, draw] = useState(0);
  const reader = useRef<ReturnType<typeof startReader> | null>(null);
  const id = (league: MyLeague): string =>
    [serverUrl, token, league.username ?? "", leagueKey(league)].join(" ");
  const keep = (league: MyLeague, week: LeagueWeek): void => {
    // A lost answer never replaces a good one that is on screen; "last week's read", a
    // finished season or a refused key does, or old advice would stay up.
    const lost = week.kind === "problem" || week.kind === "busy";
    const was = kept.get(id(league))?.week;
    // Last week's line stays while the rest is read again.
    const next =
      week.kind === "ok" && week.last === undefined && was?.kind === "ok"
        ? { ...week, last: was.last }
        : week;
    if (!lost || was?.kind !== "ok") {
      kept.set(id(league), { week: next, at: week.kind === "ok" ? now() : -Infinity });
    }
    draw((n) => n + 1);
  };
  useEffect(() => {
    const at = { fetch, serverUrl, token };
    const mine = startReader(
      (league) => loadWeek(at, league),
      keep,
      async (league, week) => {
        const fuller = await withLastWeek(at, league, week, now);
        // Onto the week that is kept now: it may have been read again meanwhile.
        const was = kept.get(id(league));
        if (fuller.kind !== "ok" || was?.week.kind !== "ok") return;
        kept.set(id(league), { ...was, week: { ...was.week, last: fuller.last } });
        draw((n) => n + 1);
      },
    );
    reader.current = mine;
    const isOldRead = (league: MyLeague): boolean =>
      now() - (kept.get(id(league))?.at ?? -Infinity) >= KEEP_MS;
    const readOld = (): void => mine.add(readFirst(leagues).filter(isOldRead));
    const woke = (): void => {
      if (document.visibilityState === "visible") readOld();
    };
    readOld();
    document.addEventListener("visibilitychange", woke);
    return () => {
      mine.stop();
      document.removeEventListener("visibilitychange", woke);
    };
  }, [leagues, serverUrl, token, fetch]);
  return {
    weekOf: (league) => kept.get(id(league))?.week ?? null,
    read: (league) => {
      kept.delete(id(league));
      reader.current?.add([league]);
      draw((n) => n + 1);
    },
  };
}

/** Its answer is still to come. */
const isWaiting = (week: LeagueWeek | null): boolean => week === null || week.kind === "busy";

const NO_WEEK = "Waiting for week 1 on ESPN.";

/** What a league with no week to read yet says in its place; `null` for one with a week. */
function waitingWords(league: MyLeague, now: number): string | null {
  if (league.noWeek) return NO_WEEK;
  return league.undrafted ? draftText(league, now) : null;
}

/** A league with a week to read: drafted, and its season not over. */
const canRead = (league: MyLeague): boolean => !league.undrafted && !league.noWeek && !league.over;

/** The leagues read by themselves. One that turns out finished keeps its place among them. */
const readFirst = (leagues: readonly MyLeague[]): readonly MyLeague[] =>
  leagues.filter(canRead).slice(0, MAX_READ);

/** What opening a league needs to know of it. */
export type OpenedLeague = Pick<MyLeague, "platform" | "leagueId" | "name" | "username">;

export interface AllLeaguesProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly now: () => number;
  readonly chooser: ChooserProps;
  /** Make it the chosen league and open its This week. */
  readonly onOpen: (league: OpenedLeague) => void;
  /** "Your players" is open in place of the cards (issue #2036). */
  readonly players?: boolean;
  /** Open it, or go back to the cards. */
  readonly onPlayers?: (open: boolean) => void;
  /** A Yahoo league to name as the source of the list's data, `null` without one. */
  readonly onFromYahoo?: (leagueId: string | null) => void;
}

const SITE = SITES;

/** A decided guillotine week, in the chance's place. */
const OUTCOMES = { through: "Through", lowest: "Lowest", tied: "Tied" } as const;

/** The scores once there are any, else what is projected; empty when neither is known. */
function scores(lineup: LineupOut): string {
  const live = stageOf(lineup) === "before" ? null : (lineup.live ?? null);
  const mine = live !== null ? live.points : lineup.startersKnown ? lineup.pointsSet : null;
  const theirs = live !== null ? live.opponentPoints : lineup.opponentPoints;
  if (mine === null) return "";
  if (theirs === null || lineup.opponent === null) return mine.toFixed(1);
  return `${mine.toFixed(1)} to ${theirs.toFixed(1)}`;
}

/** "Projected 124.1 to 128.6 vs Sunday Scaries", without "Projected" once games are on; in a
 * guillotine league how many teams are left. The two halves share a line where they fit. */
function MatchLine(props: { readonly lineup: LineupOut }): JSX.Element {
  const { lineup } = props;
  const points = scores(lineup);
  const before = points !== "" && (stageOf(lineup) === "before" || !lineup.live);
  const left = lineup.survive ? `${lineup.survive.teamsLeft} teams left` : null;
  return (
    <span class="ola-line">
      <span>
        {before && "Projected "}
        <span class="ola-score">{points}</span>
        {left !== null && (points === "" ? left : ` · ${left}`)}
      </span>{" "}
      {left === null && lineup.opponent !== null && <span>vs {lineup.opponent}</span>}
    </span>
  );
}

/** A knocked-out team: the week it went out and how many are left, not a score of 0. */
function Gone(props: { readonly work: Work; readonly lineup: LineupOut }): JSX.Element {
  const { lineup } = props;
  const league = outOf(props.work.theirs?.guillotine);
  const week = league === null ? (lineup.knockedOut?.week ?? null) : league.outWeek;
  const out = week === null ? "Your team is out" : `Out in week ${week}`;
  return (
    <div class="ola-match">
      <TeamDisc team={Number(lineup.teamId ?? 1)} name={lineup.team} mine plain />
      <span class="ola-words">
        <strong>{lineup.team}</strong>
        <span class="ola-line">
          {league === null ? out : `${out} · ${teamsLeftText(league.teams.length)}`}
        </span>
      </span>
    </div>
  );
}

/** Your team, how the week stands and, big, the chance to win it. */
function Match(props: { readonly work: Work }): JSX.Element | null {
  const lineup = props.work.mine;
  if (lineup === null) return null;
  if (lineup.knockedOut || outOf(props.work.theirs?.guillotine)) {
    return <Gone work={props.work} lineup={lineup} />;
  }
  const final = resultText(lineup);
  const bar = final === null ? barChances(lineup) : null;
  const { survive } = lineup;
  const outcome = survive ? outcomeOf(survive) : null;
  return (
    <>
      <div class="ola-match">
        <TeamDisc team={Number(lineup.teamId ?? 1)} name={lineup.team} mine plain />
        <span class="ola-words">
          <strong>{ownName(lineup.team)}</strong>
          <MatchLine lineup={lineup} />
        </span>
        {bar !== null && (
          <span class="ola-chance">
            <strong>{chance(bar.now)}</strong>{" "}
            <span>to {survive ? aimWords(survive).replace(" this week", "") : "win"}</span>
          </span>
        )}
        {outcome !== null && (
          <span class="ola-chance">
            <strong>{OUTCOMES[outcome]}</strong>
          </span>
        )}
      </div>
      {bar !== null && (
        <span class="ola-bar" data-half={!lineup.survive} aria-hidden="true">
          <i style={{ width: `${(bar.now * 100).toFixed(1)}%` }} />
          {props.work.changes > 0 && bar.best > bar.now && (
            <i data-gain style={{ width: `${((bar.best - bar.now) * 100).toFixed(1)}%` }} />
          )}
        </span>
      )}
    </>
  );
}

/** A team over the limit: that comes before any lineup change. */
function DropFirst(props: {
  readonly over: OverRosterOut;
  readonly more: number;
  readonly Face: Face;
}): JSX.Element {
  const { over, more, Face } = props;
  const [player] = over.drop;
  const rest = over.drop.length - 1;
  const named = player && `Drop ${player.name}${rest > 0 ? ` and ${rest} more` : ""}`;
  return (
    <div class="ola-job">
      {player !== undefined && <Face player={player} />}
      <span class="ola-words">
        <strong>{over.pickupsOnly ? "Drop a player to add one" : "Drop a player first"}</strong>
        <span class="ola-detail ola-who">{named ?? tooMany(over.count)}</span>
      </span>
      {more > 0 && (
        <span class="ola-worth">
          <small>{more} more to do</small>
        </span>
      )}
    </div>
  );
}

/** The first thing to do, as its own page words it, and how many more there are. */
function FirstJob(props: {
  readonly job: Job;
  readonly more: number;
  readonly Face: Face;
}): JSX.Element {
  const { job, more, Face } = props;
  const { first, second } = job;
  return (
    <div class="ola-job">
      {first.player !== null && <Face player={first.player} />}
      <span class="ola-words">
        <span class="op-name-line">
          <strong>{first.text}</strong>{" "}
          {first.player?.injury && <StatusTag status={first.player.injury} beside={first.text} />}
        </span>
        <span class="op-name-line">
          <span class="ola-detail">{second?.text ?? job.notes[0]}</span>{" "}
          {second?.player?.injury && (
            <StatusTag status={second.player.injury} beside={second.text} />
          )}
        </span>
      </span>
      <span class="ola-worth">
        {job.points !== null && (
          <span class={job.points.startsWith("+") ? "ot-up" : undefined}>{job.points}</span>
        )}{" "}
        {more > 0 && <small>{more} more to do</small>}
      </span>
    </div>
  );
}

/** Why there is nothing to do or to show. */
function Quiet(props: { readonly children: ComponentChildren }): JSX.Element {
  return <p class="ola-quiet">{props.children}</p>;
}

function Again(props: { readonly children: string; readonly onAgain: () => void }): JSX.Element {
  return (
    <div class="ola-again">
      <span>{props.children}</span>
      <AgainButton what={props.children} onClick={props.onAgain} />
    </div>
  );
}

/** Only connecting again helps, so the card says where. */
function Reconnect(props: { readonly text: string }): JSX.Element {
  return (
    <div class="ola-again">
      <span>{props.text}</span>
      <a class="ot-btn" href={YAHOO_CONNECT_PAGE}>
        Connect Yahoo
      </a>
    </div>
  );
}

const LAST_WEEK =
  "This is last week's read. Open the league on ESPN on your computer to see this week.";

/** The job a card shows and how many others there are; two defenses for one spot are one. */
function toSay(work: Work, now: number) {
  const jobs = jobsOf(work);
  const listed = jobs.length - (work.twin ? 1 : 0);
  return { first: dueFirst(jobs, now), listed, more: listed - 1 };
}

/** The leagues whose "Last week" line turned out to have nothing to say, on a day it could
 * have: next time no place is held for it, so the card doesn't grow and shrink again. One
 * still being read keeps what was noted `before`. */
function bareOf(
  leagues: readonly MyLeague[],
  weekOf: Reading["weekOf"],
  now: number,
  before: readonly string[],
): readonly string[] {
  if (!newsDay(now)) return before;
  return leagues.flatMap((league) => {
    const key = leagueKey(league);
    const week = weekOf(league);
    const last = week?.kind === "ok" ? week.last : undefined;
    return last === null || (last === undefined && before.includes(key)) ? [key] : [];
  });
}

/** How last week ended, or its place until that is read. */
function LastNews(props: {
  readonly last: LastWeek | null | undefined;
  readonly week: number | undefined;
  readonly now: number;
  /** There was none last time: no place is held for it. */
  readonly bare: boolean;
}): JSX.Element | null {
  const { last, lastComing } = lastShown(props.last, props.now, props.week);
  if (lastComing && !props.bare)
    return (
      <p class="ola-news" data-wait aria-hidden="true">
        <span>Last week: won 111.1 to 111.1</span>
      </p>
    );
  if (!last || !(props.now < last.until)) return null;
  return (
    <p class="ola-news">Last week: {last.short.charAt(0).toLowerCase() + last.short.slice(1)}</p>
  );
}

/** What stands under the league's name, by what is known of its week. */
function WeekPart(props: {
  readonly week: Exclude<LeagueWeek, { kind: "needs-key" }>;
  readonly now: number;
  readonly onAgain: () => void;
  readonly Face: Face;
  readonly bare: boolean;
}): JSX.Element {
  const { week, onAgain, Face } = props;
  if (week.kind === "over") return <Quiet>The season is over.</Quiet>;
  if (week.kind === "busy") return <Quiet>Checking this league again in a minute.</Quiet>;
  if (week.kind === "quiet" && needsYahoo(week.message)) return <Reconnect text={week.message} />;
  if (week.kind === "quiet")
    return <Quiet>{week.message === ESPN_REOPEN ? LAST_WEEK : week.message}</Quiet>;
  if (week.kind === "problem")
    return <Again onAgain={onAgain}>We couldn&apos;t load this league.</Again>;
  const { work, missing, last } = week;
  // The job due first; without any time, the one its own page lists first.
  const { first, listed, more } = toSay(work, props.now);
  return (
    <>
      <LastNews last={last} week={work.mine?.week} now={props.now} bare={props.bare} />
      <Match work={work} />
      {listed === 0 && allMarked(work) && <Quiet>{allMarkedText(work.done.length)}</Quiet>}
      {work.over ? (
        <DropFirst over={work.over} more={listed} Face={Face} />
      ) : (
        first !== undefined && listed > 0 && <FirstJob job={first} more={more} Face={Face} />
      )}
      {missing !== null && <Again onAgain={onAgain}>{`Your ${missing} didn't load.`}</Again>}
    </>
  );
}

/** A waiting card stands as tall as it was last time, so the cards under it don't move. Its
 * shapes give way where the card was lower than they are (`data-held` in the styles). */
const heldAt = (tall: number | null): { height: string } | undefined =>
  tall === null ? undefined : { height: `${tall}px` };

/** Grey shapes the size of a card's week, until it is in. */
function Waiting(): JSX.Element {
  return (
    <div class="ola-wait ots-skel-wait" aria-hidden="true">
      <span class="ots-skel-disc" />
      <span class="ots-skel-lines">
        <span class="ots-skel-bar" />
        <span class="ots-skel-bar" />
      </span>
    </div>
  );
}

/** By when the card's job has to be done (ms), `null` without a time. */
function byWhen(work: Work, now: number): number | null {
  const job = work.count === 0 ? undefined : dueFirst(jobsOf(work), now);
  const due = job === undefined ? Infinity : dueOf(job, now);
  return due === Infinity ? null : due;
}

/** A league's week without the jobs marked done on its own page. */
function unmarked(
  week: LeagueWeek | null,
  league: MyLeague,
  at: Pick<AllLeaguesProps, "storage" | "token" | "now">,
): LeagueWeek | null {
  if (week?.kind !== "ok") return week;
  const { platform, leagueId } = league;
  const { mine, theirs } = week.work;
  const shown = shownOf(platform, { lineup: mine, advice: theirs }, at.now());
  if (shown === null) return { ...week, work: oneDefense(week.work) };
  const done = marksOf(whoseMarks({ ...at, platform, leagueId }), shown);
  const isDone = (job: Job): boolean =>
    job.mark !== undefined && canMark(platform, job.claim === true) && done.has(job.mark);
  return { ...week, work: oneDefense(withoutDone(week.work, isDone)) };
}

/** What stands at the end of the league's name: by when, or that all is done. */
function Corner(props: { readonly week: LeagueWeek | null; readonly now: number }) {
  if (props.week?.kind !== "ok") return null;
  const at = byWhen(props.week.work, props.now);
  if (at !== null)
    return (
      <span class="ola-by">
        <Icon name="clock" size={14} />
        <span class="otl-sr">Before </span>
        {dayAndTime(new Date(at).toISOString(), props.now)}
      </span>
    );
  return allSet(props.week.work) ? (
    <span class="ola-by" data-set>
      <Icon name="check" size={16} /> All set
    </span>
  ) : null;
}

/** Every league still to be played waits for its draft: when the soonest one is, if
 * known. `undefined` once any has drafted, or with no league. */
export function undraftedAll(leagues: readonly MyLeague[], now: number) {
  if (leagues.length === 0 || !leagues.every((league) => league.undrafted)) return undefined;
  const dates = leagues.flatMap((l) => (l.draftAt !== null && l.draftAt > now ? [l.draftAt] : []));
  return { draftAt: dates.length > 0 ? Math.min(...dates) : null };
}

function draftText(league: MyLeague, now: number): string {
  if (league.onNow === true) return "Drafting now";
  if (league.draftAt === null || league.draftAt < now) return "Hasn't drafted yet";
  return `Drafts ${dayAndTime(new Date(league.draftAt).toISOString(), now)}`;
}

/** "scores from Sun 11:22 AM" once games have begun or ended since ESPN was read, "" otherwise:
 * those scores are not the game's, however new the read is. */
function behind(lineup: LineupOut | null): string {
  const live = lineup?.live;
  // "read" is also a matchup of two weeks, whose scores can be new.
  if (!live || stageOf(lineup) !== "read" || !(live.unscored || live.ended)) return "";
  const at = live.asOf === null ? "" : dayAndTime(live.asOf);
  return at === "" ? "older scores" : `scores from ${at}`;
}

type Face = (props: { readonly player: TapPlayer }) => JSX.Element;

/** His picture alone opens him: the rest of the card opens the league. */
const Opening: Face = ({ player }) => <Tap player={player} alone />;
/** There is no player view to ask for on Yahoo. */
const Picture: Face = ({ player }) => <Pic player={player} />;
const faceOn = (platform: MyLeague["platform"]): Face => (platform === "yahoo" ? Picture : Opening);

function LeagueCard(props: {
  readonly league: MyLeague;
  readonly reading: Reading;
  /** Past the ten read by themselves. */
  readonly byHand: boolean;
  readonly now: number;
  readonly onOpen: () => void;
  readonly onTap: () => void;
  /** How tall the card was on the last visit, while its week is on the way; else `null`. */
  readonly tall: number | null;
  /** It had no "Last week" line last time. */
  readonly bare: boolean;
}): JSX.Element {
  const { league, reading, now } = props;
  const week = reading.weekOf(league);
  const mine = week?.kind === "ok" ? week.work.mine : null;
  // Said when it matters, as the league's own pages do; what is that old is not live.
  const stale = behind(mine);
  const read = stale || (isOld(league.readAt, now) ? ageText(league.readAt, now) : "");
  const live = read === "" && mine !== null && stageOf(mine) === "live";
  return (
    <li
      class="ots-card ola-card"
      data-league={leagueKey(league)}
      data-held={props.tall !== null || undefined}
      style={heldAt(props.tall)}
      // Before the picture's own handler: his view asks about this card's league.
      onClickCapture={props.onTap}
    >
      <div class="ola-head">
        <h2>
          <button type="button" class="ola-open ot-cover" onClick={props.onOpen}>
            {league.name}
          </button>
        </h2>
        <span class="ola-site" data-behind={stale !== ""}>
          {SITE[league.platform]}
          {read !== "" && ` · ${read}`}
          {live && (
            <>
              {" · "}
              <b>Live</b>
            </>
          )}
        </span>
        <Corner week={week} now={now} />
      </div>
      <PicturesFrom platform={league.platform}>
        {waitingWords(league, now) !== null ? (
          <Quiet>{waitingWords(league, now)}</Quiet>
        ) : week?.kind === "needs-key" ? null : week !== null ? (
          <WeekPart
            week={week}
            now={now}
            onAgain={() => reading.read(league)}
            Face={faceOn(league.platform)}
            bare={props.bare}
          />
        ) : props.byHand ? (
          <button type="button" class="ot-btn ola-check" onClick={() => reading.read(league)}>
            Check this league
          </button>
        ) : (
          <Waiting />
        )}
      </PicturesFrom>
    </li>
  );
}

/** It didn't load, or only in part. */
const notLoaded = (week: LeagueWeek | null): boolean =>
  week?.kind === "problem" || (week?.kind === "ok" && week.missing !== null);

/** How many leagues nobody can speak for: ", 1 not read this week" for an old read of ESPN,
 * a Yahoo league to connect again or an answer that was lost. */
function unread(weeks: readonly (LeagueWeek | null)[]): string {
  const n = weeks.filter(
    (week) =>
      week?.kind === "problem" ||
      week?.kind === "needs-key" ||
      (week?.kind === "quiet" && (week.message === ESPN_REOPEN || needsYahoo(week.message))),
  ).length;
  return n === 0 ? "" : `, ${n} not read this week`;
}

/** What is said where no league needs anything. */
function quietSummary(works: readonly Work[], leagues: number, lost: string): string {
  const marked = works.some((work) => work.done.length > 0);
  if (works.length === leagues && works.every((work) => allSet(work) || allMarked(work))) {
    return marked ? "Nothing left to do in any league" : "All set in every league";
  }
  return `${marked ? "Nothing left to do" : "Nothing to do right now"}${lost}`;
}

/** "2 of 4 leagues need something", said once all have been looked at. The leagues past the
 * ten read by themselves count once they have been checked. */
function summary(
  leagues: readonly MyLeague[],
  first: readonly MyLeague[],
  reading: Reading,
): string {
  const left = first.filter((league) => isWaiting(reading.weekOf(league))).length;
  if (left > 0) return `Checking ${first.length - left + 1} of ${first.length} leagues…`;
  const read = leagues.filter((league) => !isWaiting(reading.weekOf(league)));
  const works = read.flatMap((league) => {
    const week = reading.weekOf(league);
    return week?.kind === "ok" ? [week.work] : [];
  });
  const need = works.filter((work) => work.count > 0).length;
  const lost = unread(read.map(reading.weekOf));
  if (need > 0 && lost !== "")
    return `${need} ${need === 1 ? "league needs" : "leagues need"} something${lost}`;
  if (need > 0) {
    if (leagues.length === 1) return "1 league needs something";
    return need === leagues.length
      ? `${need === 2 ? "Both" : `All ${need}`} leagues need something`
      : `${need} of ${read.length} leagues ${need === 1 ? "needs" : "need"} something`;
  }
  const bad = read.map(reading.weekOf).filter(notLoaded).length;
  if (bad > 0) {
    if (leagues.length === 1) return "Your league didn't fully load";
    return bad === leagues.length
      ? "Your leagues didn't fully load"
      : `${bad} of ${read.length} leagues didn't fully load`;
  }
  return quietSummary(works, leagues.length, lost);
}

/** The list of leagues, read once per visit. The one kept from before shows at once. */
export function useMyLeagues(
  props: Pick<AllLeaguesProps, "fetch" | "serverUrl" | "token" | "storage" | "now">,
): {
  readonly mine: MyLeagues | null;
  readonly again: () => void;
} {
  const { fetch, serverUrl, token, storage, now } = props;
  const username = myUsername(storage);
  const who = [serverUrl, token, username ?? ""].join(" ");
  // Yahoo's list is asked for only where Yahoo is switched on for this person.
  const yahoo = yahooAsk(storage, useKnownProbe()?.yahoo === true);
  const [mine, setMine] = useState<MyLeagues | null>(() => keptLists.get(who) ?? null);
  const [round, setRound] = useState(0);
  useEffect(() => {
    let live = true;
    void loadMyLeagues({ fetch, serverUrl, token }, username, yahoo).then((found) => {
      if (!live) return;
      rememberCount(storage, found, now());
      keepDrafts(storage, found, now());
      if (found.failed.length === 0 && found.needsKey === null) {
        keptLists.set(who, found);
        keepLeagues(storage, found.leagues.map(leagueKey), now());
      }
      setMine((was) => (JSON.stringify(was) === JSON.stringify(found) ? was : found));
    });
    return () => {
      live = false;
    };
  }, [fetch, who, storage, round, yahoo]);
  return { mine, again: () => setRound((n) => n + 1) };
}

/** A store that says this league is the chosen one, for the view of a player on its card.
 * Nothing is saved: the person's own choice stays. */
function storeFor(league: MyLeague): TextStore {
  const kept = new Map<string, string>();
  const store: TextStore = {
    getItem: (key) => kept.get(key) ?? null,
    setItem: (key, value) => void kept.set(key, value),
  };
  const { platform, leagueId, username } = league;
  chooseLinked(store, { tab: "week", platform, leagueId, username });
  return store;
}

/** The cards, with a picture on any of them opening that player as his league has him. */
function CardList(props: {
  readonly page: AllLeaguesProps;
  readonly list: ReturnType<typeof useOrder>["list"];
  readonly shown: readonly MyLeague[];
  readonly card: (league: MyLeague, onTap: () => void) => JSX.Element;
}): JSX.Element {
  const { fetch, serverUrl, token, storage } = props.page;
  const [tapped, setTapped] = useState<MyLeague | null>(null);
  const [history] = useState(() => browserTabHistory(window));
  return (
    <PlayerOpener
      platform={tapped?.platform ?? "sleeper"}
      storage={tapped === null ? storage : storeFor(tapped)}
      fetch={fetch}
      serverUrl={serverUrl}
      token={token}
      tabHistory={history}
    >
      <ul class="ola-list" ref={props.list}>
        {props.shown.map((league) => props.card(league, () => setTapped(league)))}
      </ul>
    </PlayerOpener>
  );
}

function Cards(props: AllLeaguesProps & { readonly mine: MyLeagues }): JSX.Element {
  const { mine } = props;
  const read = useWeeks(props, mine.leagues);
  const reading: Reading = {
    read: read.read,
    weekOf: (league) => unmarked(read.weekOf(league), league, props),
  };
  const first = readFirst(mine.leagues);
  useLeagueBadges(props.storage, mine.leagues, reading.weekOf, props.now);
  const refused = mine.leagues.map(reading.weekOf).find((week) => week?.kind === "needs-key");
  const over = (league: MyLeague): boolean =>
    league.over || reading.weekOf(league)?.kind === "over";
  const active = useYahooDates(
    props,
    mine.leagues.filter((league) => !over(league)),
  );
  const playing = active.filter(canRead);
  const settled = !first.some((league) => isWaiting(reading.weekOf(league)));
  const best = inOrder(active, reading.weekOf, props.now());
  const bare = (before: readonly string[]) => bareOf(active, read.weekOf, props.now(), before);
  const { shown, kept, list } = useOrder(active, best, settled, props.storage, "playing", bare);
  // Shapes stand in the card until its week is in: only then is its old height held.
  const waits = (league: MyLeague): boolean =>
    reading.weekOf(league) === null && first.includes(league) && canRead(league);
  const card = (league: MyLeague, onTap: () => void): JSX.Element => (
    <LeagueCard
      onTap={onTap}
      key={leagueKey(league)}
      league={league}
      reading={reading}
      byHand={!first.includes(league)}
      now={props.now()}
      onOpen={() => props.onOpen(league)}
      tall={waits(league) ? keptHeight(kept, leagueKey(league), innerWidth) : null}
      bare={kept?.bare?.includes(leagueKey(league)) ?? false}
    />
  );
  if (props.players) {
    return (
      <PlayersLater
        {...props}
        leagues={playing}
        ended={mine.leagues.length > 0 && mine.leagues.every(over)}
        undrafted={undraftedAll(active, props.now())}
        weekOf={read.weekOf}
        read={read.read}
        onBack={() => props.onPlayers?.(false)}
      />
    );
  }
  return (
    <>
      {refused?.kind === "needs-key" && <NeedsKey wrongKey={refused.wrongKey} />}
      {playing.length > 0 && refused === undefined && (
        <p class="ola-sum" role="status">
          {summary(playing, first, reading)}
        </p>
      )}
      <SetAllLater page={props} playing={playing} reading={reading} />
      {playing.length > 1 && refused === undefined && props.onPlayers && (
        <button type="button" class="ot-btn ola-players" onClick={() => props.onPlayers?.(true)}>
          {PLAYERS_LABEL}
        </button>
      )}
      {playing.length > 0 && refused === undefined && (
        <a class="ot-btn ola-players" href="/app/sunday-plan/">
          Your Sunday, hour by hour
        </a>
      )}
      {shown.length > 0 && <CardList page={props} list={list} shown={shown} card={card} />}
      <Finished
        {...props}
        ended={mine.leagues.filter(over)}
        active={active}
        playing={playing.length > 0}
      />
    </>
  );
}

/** Another league, or another username: the same chooser as everywhere, folded away. */
function Other(props: { readonly chooser: ChooserProps }): JSX.Element {
  const [open, setOpen] = useState(false);
  return (
    <div class="ola-other">
      <button
        type="button"
        class="ot-btn"
        aria-expanded={open}
        aria-controls="ola-chooser"
        onClick={() => setOpen(!open)}
      >
        <Icon name="plus" size={18} /> Add a league
      </button>
      {open && (
        <div id="ola-chooser" class="ots-card">
          <LeagueChooser
            {...props.chooser}
            choice={null}
            savedUser={props.chooser.choice?.username ?? props.chooser.savedUser}
          />
        </div>
      )}
    </div>
  );
}

/** "Sleeper", "Sleeper and ESPN", "Sleeper, ESPN and Yahoo". */
function sites(failed: readonly Platform[]): string {
  const names = failed.map((site) => SITE[site]);
  const last = names.pop();
  return names.length === 0 ? `${last}` : `${names.join(", ")} and ${last}`;
}

/** Yahoo asks that its data says where it is from: the page's footer does, as on a
 * league's own pages, once a Yahoo league is listed here. */
function useFromYahoo(
  mine: MyLeagues | null,
  say: ((leagueId: string | null) => void) | undefined,
): void {
  const listed = mine?.leagues.find((league) => league.platform === "yahoo")?.leagueId ?? null;
  useEffect(() => say?.(listed), [listed]);
}

/** The league this browser showed last, from what is saved here alone. */
function lastUsed(storage: TextStore): OpenedLeague | null {
  if (loadPlatform(storage) === "espn") {
    const leagueId = storage.getItem(ESPN_CHOICE_KEY);
    if (leagueId === null) return null;
    const name = keptEspnLeague(storage, leagueId)?.name ?? "";
    return { platform: "espn", leagueId, name, username: null };
  }
  if (loadPlatform(storage) === "yahoo") {
    const yahoo = loadYahooChoice(storage);
    return yahoo === null
      ? null
      : { platform: "yahoo", leagueId: yahoo.leagueId, name: yahoo.name ?? "", username: null };
  }
  const choice = loadChoice(storage);
  return choice === null
    ? null
    : {
        platform: "sleeper",
        leagueId: choice.leagueId,
        name: choice.name ?? "",
        username: choice.username,
      };
}

/** The way into the league used last while the lists are slow, down or without it. */
function LastUsed(
  props: AllLeaguesProps & { readonly mine: MyLeagues | null },
): JSX.Element | null {
  const used = lastUsed(props.storage);
  // One a link named and that never answered gets no card.
  const last =
    used !== null && neverAnswered(props.storage, used.platform, used.leagueId) ? null : used;
  // Listed, or renewed into a league that is: last year's would show its name twice.
  const listed = props.mine?.leagues.some(
    (league) =>
      league.platform === last?.platform &&
      (league.leagueId === last.leagueId || league.renewedFrom === last.leagueId),
  );
  if (last === null || listed === true) return null;
  // Yahoo: this season's league of the same name has a card, and the old one would be twice.
  if (last.platform === "yahoo" && renewedIn(last, props.mine?.leagues ?? [])) return null;
  return (
    <div class="ots-card ola-card ola-last">
      <div class="ola-head">
        <h2>
          <button type="button" class="ola-open ot-cover" onClick={() => props.onOpen(last)}>
            {last.name !== "" ? last.name : "Your last league"}
          </button>
        </h2>
        <span class="ola-site">{SITE[last.platform]}</span>
      </div>
    </div>
  );
}

/** Why there is no league to list: a key, a list that didn't load, or none this season. */
function NoneListed(props: {
  readonly mine: MyLeagues;
  readonly onAgain: () => void;
}): JSX.Element {
  const { mine } = props;
  if (mine.needsKey === null && mine.failed.length === 0)
    return <p role="status">We didn't find any leagues for you this season.</p>;
  return (
    <>
      {mine.needsKey !== null && <NeedsKey wrongKey={mine.needsKey.wrongKey} />}
      {mine.failed.length > 0 && (
        <Problem
          page
          what="your leagues"
          message="Try again in a minute."
          onRetry={props.onAgain}
        />
      )}
    </>
  );
}

/** Your players is drawn in the same place, with a help of its own. */
function helpFor(players: boolean | undefined): string {
  return players ? "league/your-players" : "league/leagues";
}

export function AllLeagues(props: AllLeaguesProps): JSX.Element {
  const { mine, again } = useMyLeagues(props);
  const none = mine !== null && mine.leagues.length === 0;
  useFromYahoo(mine, props.onFromYahoo);
  return (
    <div class="ola">
      <PageTitle id="ola-title" help={helpFor(props.players)}>
        {props.players ? PLAYERS_LABEL : LEAGUES_LABEL}
      </PageTitle>
      {mine === null && <Loading shape="rows">Finding your leagues…</Loading>}
      {none && <NoneListed mine={mine} onAgain={again} />}
      {!props.players && <LastUsed {...props} mine={mine} />}
      {mine !== null && mine.leagues.length > 0 && <Cards {...props} mine={mine} />}
      {mine !== null && mine.leagues.length > 0 && mine.failed.length > 0 && (
        <Again onAgain={again}>{`Your ${sites(mine.failed)} leagues didn't load.`}</Again>
      )}
      {mine?.yahooEnded === true && <Reconnect text={YAHOO_AGAIN} />}
      {mine !== null && !props.players && <Other chooser={props.chooser} />}
    </div>
  );
}
