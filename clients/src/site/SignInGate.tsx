/** The one screen a page shows someone who isn't signed in (#1304): its title, then one
 * card that says what signing in gets them, with the sign-in button (or the access key
 * field where the server has no Google sign-in). Nothing else of the page is drawn. */
import held from "../../../backend/src/ontheclock/seasons_past/last_season.json";
import { browserStore } from "./browser-store";
import type { ComponentChildren, JSX } from "preact";
import { useEffect } from "preact/hooks";

import { accountWords } from "../dashboard/front/account-words";
import { sampleAddress } from "../sample/pages";
import { SiteFooter } from "../ui/SiteNav";
import { askAccountAgain, signInEnded, useProbeState, type Signup } from "./account-probe";
import { GatePicture } from "./GatePicture";
import { EndedWords, KeyForm } from "./KeyForm";
import { PageHeader, saidAbove } from "./PageHeader";
import { PageTitle } from "./PageTitle";
import { keepReturn, returnTab } from "./return-tab";
import { wasSignedIn } from "./signed-in-note";
import { Skeleton } from "./Skeleton";

/** Whether to draw `SignInPage` in place of the page: the server asked for a key, Google
 * sign-in is offered and this browser has neither a session nor a key, or (with no key)
 * the server hasn't said yet, so that the page never shows and then vanishes. A browser
 * that was signed in last time, or has the person's league (`known`), doesn't wait for
 * that answer: on a weak signal it takes seconds, and it is nearly always still signed in. */
export function useSignedOut(token: string, asked: boolean, known = false): boolean {
  const probe = useProbeState();
  if (asked) return true;
  if (token !== "") return false;
  if (probe === undefined) return !known && !signedInBefore();
  return probe?.google === true && !probe.signedIn;
}

function signedInBefore(): boolean {
  return wasSignedIn(browserStore());
}

/** Drawn where a part of a page learns the server wants a key: tells the page, which then
 * draws the gate in place of everything. */
export function Locked(props: {
  readonly wrongKey: boolean;
  readonly onLock: (wrongKey: boolean) => void;
}): null {
  useEffect(() => props.onLock(props.wrongKey), [props.wrongKey]);
  return null;
}

const WORDS = {
  panel: [
    "Live draft",
    "Sign in to follow this draft",
    "You'll come back to this draft once you're signed in.",
  ],
  league: ["League", "Sign in to see your league", "Works with Sleeper and ESPN leagues."],
  moves: [
    "Who went where",
    "Sign in to see who went where",
    "Every NFL player Sleeper lists somewhere new.",
  ],
  touchdowns: [
    "Touchdown luck",
    "Sign in to see touchdown luck",
    "Who has scored more or fewer than his chances were worth.",
  ],
  start: [
    "Who to start",
    "Sign in to compare players",
    "This week's expected points for any two to four players.",
  ],
  board: ["Board", "Sign in to see your tiers", "Every player ranked for your league's scoring."],
  rookies: ["Rookies", "Sign in to see this year's rookies", "Depth chart, rank and average pick."],
  scouting: ["Scouting", "Sign in to scout your league", "How each manager in your league drafts."],
  survivor: ["Survivor pool", "Sign in to plan your pool", "Every club's chance, week by week."],
  leaders: ["Best of the week", "Sign in to see the week's best", "The best team and the leaders."],
  schedule: ["Schedule", "Sign in to see the schedule", "Every club's opponents and byes."],
  teams: ["Depth charts", "Sign in to see depth charts", "Every NFL team and who is hurt."],
  scoring: ["Your scoring", "Sign in to see your scoring", "Who is worth more in your league."],
  corrections: [
    "Score corrections",
    "Sign in to see corrections",
    "What changed after your games were over.",
  ],
  career: ["Your career", "Sign in to see your career", "Your leagues, season by season."],
  standings: ["Standings", "Sign in to see the standings", "The NFL's eight divisions."],
  rewind: [
    "Past draft",
    "Sign in to replay a draft",
    "See how your draft would have gone with Handcuff.",
  ],
  picks: ["Pick the winners", "Sign in to pick the winners", "Your record is kept for you."],
  "nfl-playoffs": ["Playoffs", "Sign in to see the playoff bracket", ""],
  "playoff-pool": ["Playoff pool", "Sign in to see the playoff pool", ""],
  "season-values": [
    "Steals and busts",
    "Sign in to see the steals and busts",
    "Who gave more or less than his usual pick.",
  ],
  dynasty: ["Dynasty values", "Sign in to see dynasty values", ""],
  outlook: ["Game weather", "Sign in to see this week's weather", ""],
  "next-season": [
    "Draft picks",
    "Sign in to see next season's picks",
    "Where players go in next season's drafts so far.",
  ],
  injuries: [
    "Practice report",
    "Sign in to see the practice report",
    "Who practiced on which day.",
  ],
  preseason: [
    "Preseason",
    "Sign in to see the preseason games",
    "Who played, and who got the ball.",
  ],
  sunday: ["Your Sunday", "Sign in to see your Sunday", "Which game to turn on."],
  rankings: ["Rankings", "Sign in to see the rankings", "This week and the rest of the season."],
  "player-stats": ["Player stats", "Sign in to see player stats", "Any season since 1999."],
  timeout: [
    "How long out",
    "Sign in to see how long players miss",
    "What happened to others with the same injury.",
  ],
  stats: [
    "How it did",
    "Sign in to see how it did",
    "What the advice would have done in past drafts.",
  ],
  strategies: [
    "Draft strategies",
    "Sign in to see which strategies work",
    "Well-known plans, tested against the advice.",
  ],
  seasons: [
    "Best seasons",
    "Sign in to see the best seasons",
    "Every year since 1999, in your league's scoring.",
  ],
  rounds: [
    "What each round gives",
    "Sign in to see what each round gives",
    "How often a pick paid off, round by round.",
  ],
  away: [
    "Set up your draft",
    "Sign in to see your list",
    "Made from your plan and your list on the Board.",
  ],
  monday: [
    "Monday mock",
    "Sign in for your Monday mock",
    "Your league, drafted once a week with the newest rankings.",
  ],
  ages: ["How old the best are", "Sign in to see how old the best are", "By position, since 1999."],
  "who-is-it": [
    // No "?": the small cut of the headline font has no such letter.
    "Who is it",
    "Sign in to play today's puzzle",
    "Name a player from his best fantasy season, in six guesses.",
  ],
  "past-year": [
    "Draft a past year",
    "Sign in to draft an old season",
    `Pick a year from 2015 to ${held.lastSeason} and see how your team did.`,
  ],
  roles: ["Playing time", "Sign in to see who is playing more", "Snaps, targets and carries."],
  offenses: [
    "How offenses play",
    "Sign in to see how each team plays",
    "Pace, pass share and who gets the ball.",
  ],
  "with-without": [
    "With and without",
    "Sign in to see who does better when a teammate is out",
    "Both averages, and every game behind them.",
  ],
  "near-the-goal": [
    "Chances near the goal line",
    "Sign in to see who gets the ball there",
    "Carries and targets inside the 20.",
  ],
  depth: [
    "Depth chart watch",
    "Sign in to see who moved on the depth charts",
    "Who went up or down each NFL team's chart, day by day.",
  ],
  trending: [
    "Trending",
    "Sign in to see who is trending",
    "Whom everybody is adding and dropping, and whether he is free in your leagues.",
  ],
  today: [
    "Player news",
    "Sign in to see what changed",
    "Injuries, moves and playing time, your players first.",
  ],
  record: [
    "Lineup record",
    "Sign in to see your lineup record",
    "Every swap we advised, and how it came out.",
  ],
  season: ["Your season", "Sign in to see your season", "Your season as a few cards to send."],
  yearbook: [
    "Yearbook",
    "Sign in to see your yearbook",
    "Your season in one book, to print or keep.",
  ],
  account: [
    "Account",
    "Sign in to see your account",
    "What Handcuff keeps about you, and how to delete it.",
  ],
} as const;

export type GatedPage = keyof typeof WORDS;

/** The page the header marks as open. Some are in no part of the menu: "Who should I start?",
 * and the weather, injury, best seasons, rounds, ages, puzzle, touchdown, club change, picks, lineup record and
 * season cards pages, so none for them. */
type Unlisted =
  | "start"
  | "outlook"
  | "injuries"
  | "preseason"
  | "seasons"
  | "ages"
  | "rounds"
  | "who-is-it"
  | "past-year"
  | "touchdowns"
  | "moves"
  | "away"
  | "monday"
  | "today"
  | "depth"
  | "picks"
  | "record"
  | "season"
  | "player-stats"
  | "yearbook";
const UNLISTED: ReadonlySet<GatedPage> = new Set<Unlisted>([
  "start",
  "outlook",
  "injuries",
  "preseason",
  "seasons",
  "rounds",
  "ages",
  "who-is-it",
  "past-year",
  "touchdowns",
  "moves",
  "away",
  "monday",
  "today",
  "depth",
  "picks",
  "record",
  "season",
  "player-stats",
  "yearbook",
]);
export const headerOf = (page: GatedPage): Exclude<GatedPage, Unlisted | "sunday"> | null => {
  if (page === "sunday") return "league";
  return UNLISTED.has(page) ? null : (page as Exclude<GatedPage, Unlisted | "sunday">);
};

/** The title over the sign-in card. */
export const gateTitle = (page: GatedPage): string => WORDS[page][0];

/** A closed door with its handle: ours, drawn in the text color. */
function Door(): JSX.Element {
  return (
    <svg class="ots-gate-art" viewBox="0 0 64 64" aria-hidden="true" focusable="false">
      <path d="M14 56V10a2 2 0 0 1 2-2h32a2 2 0 0 1 2 2v46" />
      <path d="M6 56h52" />
      <circle class="ots-gate-knob" cx="41" cy="33" r="3" />
    </svg>
  );
}

/** What signing in gets, and who can: not said to someone whose sign-in just ran out. */
function Offer(props: {
  readonly sentence: string;
  readonly signup: Signup | undefined;
}): JSX.Element {
  const { gate } = accountWords(props.signup);
  return (
    <>
      {props.sentence !== "" && <p>{props.sentence}</p>}
      {gate !== null && <p>{gate}</p>}
    </>
  );
}

/** A look at the sample league before signing in, on the tab that was asked for: the one
 * in the address, or the one the person will be brought back to. */
function SampleFirst(): JSX.Element {
  const asked = window.location.hash.replace(/^#/, "").split("/")[0] || returnTab(window);
  return (
    <a class="ots-gate-sample" href={sampleAddress(asked)}>
      See a sample league first
    </a>
  );
}

export function SignInPage(props: {
  readonly page: GatedPage;
  readonly wrongKey: boolean;
  readonly onKey: (key: string) => void;
  /** The footer's current link, where the page is in the footer. */
  readonly current?: string;
  /** What just happened, said above the card ("You're signed out."). */
  readonly note?: string;
  /** The League page's box for a look without an account. */
  readonly look?: JSX.Element;
  /** What this browser keeps and can show signed out, under the card. */
  readonly children?: ComponentChildren;
}): JSX.Element {
  const [title, heading, sentence] = WORDS[props.page];
  const probe = useProbeState();
  // This card shows only to someone just turned away: where the server last said signed in,
  // the sign-in may have run out since.
  useEffect(() => {
    if (probe?.signedIn) void askAccountAgain();
  }, [probe?.signedIn]);
  // Said in place of what signing in gets: this person knows already.
  const ended = props.note === undefined && probe?.signedIn === false && signInEnded();
  // Google's way there and back loses the open League tab unless it is noted.
  useEffect(() => {
    if (props.page === "league") keepReturn(window);
  }, [props.page]);
  const trade = ended && props.page === "league" && returnTab(window) === "trade";
  return (
    <div class="ots-frame">
      <PageHeader page={headerOf(props.page)} heading={null} />
      <PageTitle said={saidAbove(headerOf(props.page), title)}>{title}</PageTitle>
      {props.note !== undefined && (
        <p class="ots-status" role="status">
          {props.note}
        </p>
      )}
      {probe === undefined ? (
        <>
          <p class="ot-sr" role="status">
            Loading…
          </p>
          <Skeleton shape="card" />
        </>
      ) : (
        <section class="ots-card ots-gate" aria-labelledby="ots-gate-title">
          <Door />
          <h2 id="ots-gate-title">{heading}</h2>
          {ended ? (
            <EndedWords more={trade ? " Players picked for a trade need picking again." : ""} />
          ) : (
            <Offer sentence={sentence} signup={probe?.signup} />
          )}
          <KeyForm bare wrongKey={props.wrongKey} onKey={props.onKey} />
          {/* Not for someone whose sign-in just ran out: they know the app. */}
          {props.page === "league" && !ended && (
            <>
              {props.look}
              <SampleFirst />
            </>
          )}
          <GatePicture page={props.page} ended={ended} />
        </section>
      )}
      {props.children}
      <SiteFooter {...(props.current === undefined ? {} : { current: props.current })} />
    </div>
  );
}
