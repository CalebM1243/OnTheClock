/**
 * Choosing the league the League page reads: the league bar above the tabs (the league's
 * name, where it is, "Switch league") and the chooser it opens. The same chooser stands
 * in place of a tab's panel while no league is chosen yet.
 *
 * Sleeper: type your username and pick from your leagues, or paste a league link.
 * ESPN: pick from the leagues the extension sent.
 * League names are other people's text: shown as text only, never as HTML.
 */
import { AgainButton } from "../site/AgainButton";
import { Fragment, type ComponentChildren, type JSX, type RefObject } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { EspnLeagueKept, SleeperUserLeague } from "../core/api.gen";
import { keepEspnLeagues, keptEspnLeague, keptEspnLeagues } from "../site/espn-names";
import type { TextStore } from "../dashboard/remembered";
import { Back } from "./Back";
import { useTwoColumns } from "./two-columns";
import { LeagueSheetLater, loadLeagueSheet } from "./more-loader";
import {
  ESPN_CHOICE_KEY,
  LOAD_TIMEOUT_MS,
  leagueIdFromInput,
  loadChoice,
  loadSleeperKind,
  loadUserLeagues,
  oldReadText,
  NO_SLEEPER_USER,
  validUsername,
  type LeagueChoice,
  type LeagueFetch,
  type ListedEspnLeague,
  type LoadedLeagues,
  type LoadedUserLeagues,
  type Platform,
  rememberEspnLeagues,
  yahooForKey,
} from "./load";
import { loadListedEspn, loadEspnNames } from "./espn-listed";
import { IDP_NOTICE } from "../core/idp";
import { Icon } from "../site/Icon";
import { KeyForm } from "../site/KeyForm";
import { isSleeperId, rememberTeam, shownUser } from "../site/sleeper-id";
import { TeamDisc } from "../site/TeamDisc";
import { EspnSteps, NotRenewed } from "./EspnSteps";
import { NoLeagueYet, NotNow } from "./StartFoot";
import { usernameProblem } from "../core/username";
import { peekHref } from "../dashboard/front/stranger";
import {
  noLeaguesYet,
  otherPlatform,
  whatWasPasted,
  YAHOO_PASTED_ON,
  type Problem,
} from "./pasted";
import type { TabHistory } from "./tab-history";
import { GetExtension, useHasExtension } from "../ui/GetExtension";
import { useAccountProbe } from "../site/account-probe";
import { siteName } from "./choice";
import { YahooChooser } from "./YahooChooser";
import { TeamPick, type Picked } from "./TeamPick";

export interface ChooserProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly onKey: (key: string) => void;
  readonly platform: Platform;
  /** `tapped`: the person pressed that site's button, so the keyboard stays on it. Left out
   * when the page switches on its own. */
  readonly onPlatform: (platform: Platform, tapped?: boolean) => void;
  /** The Sleeper or Yahoo league in use, if any. */
  readonly choice: LeagueChoice | null;
  readonly onSleeper: (choice: LeagueChoice) => void;
  readonly onEspn: (leagueId: string, byItself?: boolean) => void;
  readonly onYahoo: (league: { readonly leagueId: string; readonly name: string }) => void;
  /** A site's list of leagues came back, with this many still being played. `true`: the
   * page of all leagues opens instead, so nothing is to be listed or picked here. */
  readonly onListed?: (site: Platform, playing: number) => boolean;
  /** The Sleeper username typed before, kept so a trip to sign in doesn't lose it. */
  readonly savedUser?: string | undefined;
  readonly onUserTyped?: (user: string) => void;
  /** `savedUser` is the name whose league the front page has just shown: it is looked up
   * without another press. */
  readonly userShown?: boolean | undefined;
  /** The clock (tests move it). */
  readonly now?: () => number;
  /** The first choice, on the start page: the two sites are two cards with what each needs,
   * a found username folds away, and a person's only league opens by itself. */
  readonly start?: boolean;
}

const SITES = {
  sleeper: { name: "Sleeper", needs: "Just your username" },
  espn: { name: "ESPN", needs: "Set up once on a computer" },
  yahoo: { name: "Yahoo", needs: "Connect your Yahoo account" },
} as const;

function Platforms(props: ChooserProps & { readonly yahoo: boolean }): JSX.Element {
  // Yahoo only where it is switched on, or already chosen (its page then says what is wrong).
  const yahoo = props.yahoo || props.platform === "yahoo";
  const names: readonly Platform[] = yahoo ? ["sleeper", "espn", "yahoo"] : ["sleeper", "espn"];
  return (
    <div
      class={props.start === true ? "otl-sites" : "otl-platforms"}
      role="group"
      aria-label="Platform"
    >
      {names.map((name) => (
        <button
          key={name}
          type="button"
          data-platform={name}
          aria-pressed={props.platform === name}
          onClick={() => props.onPlatform(name, true)}
        >
          {props.start === true ? (
            <>
              <strong>{SITES[name].name}</strong>
              <span>{SITES[name].needs}</span>
            </>
          ) : (
            SITES[name].name
          )}
        </button>
      ))}
    </div>
  );
}

/** Whether this account may choose a Yahoo league (the server's `yahoo_leagues` switch). */
function useYahooOn(props: ChooserProps): boolean {
  const { serverUrl, fetch, token } = props;
  const probe = useAccountProbe();
  const [withKey, setWithKey] = useState(false);
  useEffect(() => {
    setWithKey(false);
    if (token === "") return undefined;
    let live = true;
    void yahooForKey(fetch, serverUrl, token).then((on) => {
      if (live) setWithKey(on);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token]);
  return probe?.yahoo === true || withKey;
}

/** The chooser: platform switch, then the platform's list. */
export function LeagueChooser(props: ChooserProps): JSX.Element {
  const yahoo = useYahooOn(props);
  return (
    <div class="otl-chooser">
      <Platforms {...props} yahoo={yahoo} />
      {props.platform === "sleeper" ? (
        <SleeperChooser {...props} yahoo={yahoo} />
      ) : props.platform === "yahoo" ? (
        <YahooChooser {...props} current={props.choice?.leagueId ?? null} />
      ) : (
        <EspnChooser {...props} />
      )}
    </div>
  );
}

const STAGE: Readonly<Record<string, string>> = {
  pre_draft: "not drafted yet",
  drafting: "drafting now",
  complete: "season over",
};

function teamsText(league: SleeperUserLeague): string {
  const teams = league.teams === null ? "" : `${league.teams} teams`;
  const stage = STAGE[league.status ?? ""] ?? "";
  return [teams, league.formatName || (league.guillotine ? "guillotine" : ""), stage]
    .filter((p) => p !== "")
    .join(" · ");
}

/** The league link's fold stands open after "Check the link", and when the search found nothing. */
const pasteOpen = (checking: boolean, done: LoadedUserLeagues | null): boolean =>
  checking || (done?.kind !== "needs-key" && foundNone(done));

function SleeperChooser(props: ChooserProps & { readonly yahoo: boolean }): JSX.Element {
  const [user, setUser] = useState(props.choice?.username ?? props.savedUser ?? "");
  // People write their name as "@name"; Sleeper's names have no "@".
  const typed = (written: string): void => {
    const next = written.replace(/^\s*@/, "");
    setUser(next);
    props.onUserTyped?.(next);
  };
  const [problem, setProblem] = useState<Problem | null>(null);
  const [found, setFound] = useState<LoadedUserLeagues | "loading" | null>(null);
  const done = found !== null && found !== "loading" ? found : null;
  // A league link without a username: that league's teams, in place of the boxes.
  const [link, setLink] = useState("");
  const [teamsOf, setTeamsOf] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  // The name Sleeper doesn't know: a league link is not opened with it.
  const [unknown, setUnknown] = useState<string | null>(null);
  if (teamsOf !== null) {
    return (
      <TeamPick
        serverUrl={props.serverUrl}
        fetch={props.fetch}
        token={props.token}
        leagueId={teamsOf}
        onKey={props.onKey}
        onBack={() => {
          setTeamsOf(null);
          setChecking(true);
        }}
        onPick={(picked) => openPicked(props, typed, teamsOf, picked)}
      />
    );
  }
  return (
    <>
      <FindLeagues
        {...props}
        user={user}
        onUser={typed}
        found={found}
        onFound={setFound}
        problem={problem}
        onProblem={setProblem}
        onUnknown={setUnknown}
        onLeagueLink={(pasted, leagueId) => {
          typed("");
          setLink(pasted);
          setTeamsOf(leagueId);
        }}
      />
      {problem !== null && (
        <p class="otd-problem" role="alert">
          {problem.message}
          {problem.link === undefined ? null : (
            <>
              {" "}
              <a href={problem.link.href}>{problem.link.label}</a>
            </>
          )}
        </p>
      )}
      {problem?.where === true && <WhereIsIt />}
      <PasteLeague
        yahoo={props.yahoo}
        open={pasteOpen(checking, done)}
        link={link}
        onLink={setLink}
        onTeams={setTeamsOf}
        user={user.trim() === unknown ? "" : user}
        known={done?.kind === "ok" ? done.leagues : []}
        onProblem={setProblem}
        onSleeper={props.onSleeper}
      />
    </>
  );
}

/** A team chosen from a link's list: opened as if that username had been typed. */
function openPicked(
  props: ChooserProps,
  typed: (user: string) => void,
  leagueId: string,
  { user, team, league }: Picked,
): void {
  rememberTeam(props.storage, user, team);
  typed(user);
  const chosen = { leagueId, username: user };
  props.onSleeper(league === null ? chosen : { ...chosen, name: league });
}

/** Under an answer that says the name is wrong: where the right one is, a tap away. */
function WhereIsIt(): JSX.Element {
  return (
    <details class="otl-more otl-where">
      <summary>Where do I find it?</summary>
      <p>
        In the Sleeper app, tap your profile icon at the bottom left. Your username is in the
        settings there.
      </p>
    </details>
  );
}

/** The searches nobody has to press for. */
function useSearches(props: ChooserProps, untouched: () => boolean, search: () => void): void {
  // With a league already chosen, "Switch league" shows your leagues straight away.
  useEffect(() => {
    if (props.choice !== null) search();
  }, []);
  // Straight from the front page, signed in by now: their league, not the same question again.
  const signedIn = useAccountProbe()?.signedIn === true || props.token !== "";
  const shown = props.start === true && props.userShown === true && signedIn;
  useEffect(() => {
    if (shown && untouched()) search();
  }, [shown]);
}

/** Username, "Find my leagues", and what came back: the list, or why there is none. */
function FindLeagues(
  props: ChooserProps & {
    readonly user: string;
    readonly onUser: (user: string) => void;
    readonly found: LoadedUserLeagues | "loading" | null;
    readonly onFound: (found: LoadedUserLeagues | "loading" | null) => void;
    readonly problem: Problem | null;
    readonly onProblem: (problem: Problem | null) => void;
    /** Sleeper has nobody by this name. */
    readonly onUnknown: (user: string) => void;
    /** A league link was put in the username box. */
    readonly onLeagueLink: (pasted: string, leagueId: string) => void;
  },
): JSX.Element {
  const { serverUrl, fetch, token, user, found, onFound, start = false } = props;
  const latest = useRef(0);
  const box = useRef<HTMLInputElement>(null);
  const pick = (league: SleeperUserLeague): void =>
    props.onSleeper({ leagueId: league.leagueId, username: user.trim(), name: league.name });
  const search = (): void => {
    const wrong = usernameProblem(user);
    if (wrong !== null) {
      latest.current += 1; // an answer still on its way is for another name
      if (found === "loading") onFound(null);
      const pasted = whatWasPasted(user);
      const leagueId = pasted === "sleeper-league" ? leagueIdFromInput(user) : null;
      props.onProblem(leagueId === null ? (otherPlatform(pasted) ?? wrong) : null);
      if (leagueId !== null) props.onLeagueLink(user.trim(), leagueId);
      return;
    }
    props.onProblem(null);
    onFound("loading");
    const mine = ++latest.current;
    void loadUserLeagues(fetch, serverUrl, token, user, LOAD_TIMEOUT_MS, true).then((result) => {
      if (mine !== latest.current) return;
      if (result.kind === "problem" && result.message === NO_SLEEPER_USER)
        props.onUnknown(user.trim());
      if (result.kind === "ok" && opensAll(props, result.leagues, user)) return;
      const only = start && result.kind === "ok" ? onlyOne(result.leagues) : null;
      if (only !== null) pick(only);
      else onFound(result);
    });
  };
  const done = found !== null && found !== "loading" ? found : null;
  useSearches(props, () => found === null && user === props.savedUser, search);
  // A key typed into the form below the search lets the search go on.
  useEffect(() => {
    if (done?.kind === "needs-key" && token !== "") search();
  }, [token]);
  const again = (): void => {
    onFound(null);
    setTimeout(() => box.current?.focus(), 0);
  };
  const form = (
    <UserForm
      user={user}
      box={box}
      hint={start}
      busy={found === "loading"}
      onUser={props.onUser}
      onSearch={search}
    />
  );
  // Someone switching came for the list: it stands first, the username under a fold.
  const switching = props.choice !== null;
  const listed = start && done?.kind === "ok" && done.leagues.length > 0;
  return (
    <>
      {listed && <FoundFor user={user} storage={props.storage} onChange={again} />}
      {!listed && !switching && form}
      <FoundCount found={done} />
      {found === "loading" && <p class="ots-status">Looking for your leagues…</p>}
      <SearchAnswer {...props} answer={done} onPick={pick} />
      {!listed && switching && (
        <details class="otl-more otl-paste" open={foundNone(done) ? true : undefined}>
          <summary>Use another username</summary>
          {form}
        </details>
      )}
    </>
  );
}

/** Told how many Sleeper leagues are being played. The name is kept first: the page of all
 * leagues reads it, with no league chosen yet. */
function opensAll(
  props: ChooserProps & { readonly onUser: (user: string) => void },
  leagues: readonly SleeperUserLeague[],
  user: string,
): boolean {
  if (props.onListed === undefined) return false;
  props.onUser(user.trim());
  // Looking at someone else's leagues says nothing of how many are this person's.
  const mine = loadChoice(props.storage)?.username.toLowerCase();
  if (mine !== undefined && mine !== user.trim().toLowerCase()) return false;
  // Last season's leagues are not leagues being played.
  const playing = leagues.filter((l) => !l.lastSeason && l.status !== "complete");
  return props.onListed("sleeper", playing.length);
}

const opensAllEspn = (props: ChooserProps, leagues: readonly EspnLeagueKept[]): boolean =>
  props.onListed?.("espn", leagues.filter((l) => !l.seasonOver).length) === true;

function UserForm(props: {
  readonly user: string;
  readonly box: { current: HTMLInputElement | null };
  /** Say where the username is, for a first visit. */
  readonly hint: boolean;
  readonly busy: boolean;
  readonly onUser: (user: string) => void;
  readonly onSearch: () => void;
}): JSX.Element {
  return (
    <form
      class="otl-find"
      onSubmit={(event) => {
        event.preventDefault();
        props.onSearch();
      }}
    >
      <div class="otl-user">
        <label>
          Your Sleeper username
          <input
            ref={props.box}
            autocomplete="username"
            autocapitalize="none"
            spellcheck={false}
            // Long enough for a league link pasted here by mistake.
            maxLength={200}
            // Chosen from the league's list: Sleeper's number for them is never shown.
            value={isSleeperId(props.user) ? "" : props.user}
            aria-describedby={props.hint ? "otl-user-hint" : undefined}
            onInput={(event) => props.onUser((event.target as HTMLInputElement).value)}
          />
        </label>
        {props.hint && (
          <small id="otl-user-hint">It's on your Sleeper profile. No password needed.</small>
        )}
      </div>
      <button
        type="submit"
        class="ot-btn"
        data-kind="primary"
        disabled={props.busy}
        data-busy={props.busy}
      >
        Find my leagues
      </button>
    </form>
  );
}

/** What the search came back with: the leagues, a sign-in, or what went wrong. */
function SearchAnswer(
  props: ChooserProps & {
    readonly user: string;
    readonly answer: LoadedUserLeagues | null;
    /** Said under the search instead: one answer shows at a time. */
    readonly problem: Problem | null;
    readonly onPick: (league: SleeperUserLeague) => void;
  },
): JSX.Element | null {
  const { answer } = props;
  switch (answer?.kind) {
    case "needs-key":
      return (
        <NeedsSignIn
          wrongKey={answer.wrongKey}
          token={props.token}
          user={props.user}
          onKey={props.onKey}
        />
      );
    case "problem":
      return props.problem !== null ? null : (
        <>
          <p class="otd-problem" role="alert">
            {answer.message}
          </p>
          {answer.message === NO_SLEEPER_USER && <WhereIsIt />}
        </>
      );
    case "ok":
      return (
        <>
          <LeagueList
            user={props.user}
            now={(props.now ?? Date.now)()}
            leagues={answer.leagues}
            current={props.choice?.leagueId ?? null}
            onPick={props.onPick}
          />
          <ListCut found={answer} />
        </>
      );
    default:
      return null;
  }
}

/** The league to open without asking: the only one of this season, unless it is over.
 * Last season's rows don't count. */
function onlyOne(leagues: readonly SleeperUserLeague[]): SleeperUserLeague | null {
  const [first, second] = leagues.filter((league) => !league.lastSeason);
  return first !== undefined && second === undefined && first.status !== "complete" ? first : null;
}

/** Whose leagues are listed, in place of the form that found them. */
function FoundFor(props: {
  readonly user: string;
  readonly storage: TextStore;
  readonly onChange: () => void;
}): JSX.Element {
  return (
    <p class="otl-found">
      <span>
        Leagues of <strong>{shownUser(props.storage, props.user.trim()) || "your team"}</strong>
      </span>
      <button type="button" class="ot-btn" data-kind="quiet" onClick={props.onChange}>
        Not you?
      </button>
    </p>
  );
}

/** The most leagues the server lists for one username (`MAX_LISTED_LEAGUES` in
 * `backend/src/ontheclock/api/waivers.py`). */
export const LIST_LIMIT = 50;

/** A full list may have been cut: said under it, with the way to the rest (issue #1456). */
function ListCut(props: { readonly found: LoadedUserLeagues | null }): JSX.Element | null {
  if (props.found?.kind !== "ok" || props.found.leagues.length < LIST_LIMIT) return null;
  return (
    <p class="otl-note">
      These are your first {LIST_LIMIT} leagues. For another one, use its league link below.
    </p>
  );
}

/** "3 leagues found", for screen readers: the line is always there, so the count is spoken. */
function FoundCount(props: { readonly found: LoadedUserLeagues | null }): JSX.Element {
  const count = props.found?.kind === "ok" ? props.found.leagues.length : 0;
  return (
    <p class="otl-sr" role="status">
      {count === 0 ? "" : `${count} ${count === 1 ? "league" : "leagues"} found`}
    </p>
  );
}

/** What a search answers when it needs a sign-in. The League page already shows the
 * sign-in form above the chooser when Google is on (StartPage.tsx): not shown twice. */
function NeedsSignIn(props: {
  readonly wrongKey: boolean;
  readonly token: string;
  /** The username searched for. */
  readonly user: string;
  readonly onKey: (key: string) => void;
}): JSX.Element {
  const probe = useAccountProbe();
  // Nobody is signed in and no key is saved: the front page can still show this league,
  // read by the browser from Sleeper (dashboard/front/Peek.tsx).
  const peek = props.token === "" && usernameProblem(props.user) === null && (
    <p class="otl-start-none">
      No account yet? <a href={peekHref(props.user)}>See your league without one</a>
    </p>
  );
  if (props.token === "" && probe?.google === true && !probe.signedIn) {
    return (
      <>
        <p class="ots-status" role="status">
          Sign in above first, then find your leagues.
        </p>
        {peek}
      </>
    );
  }
  return (
    <>
      <KeyForm wrongKey={props.wrongKey} onKey={props.onKey} />
      {peek}
    </>
  );
}

/** The league link: for a league the list does not show, or when it is down. Under
 * a fold, so the page asks one thing at a time; open at once when the search failed. */
function PasteLeague(props: {
  readonly open: boolean;
  readonly link: string;
  readonly onLink: (link: string) => void;
  /** A link and no username that can be used: ask which of the league's teams is theirs. */
  readonly onTeams: (leagueId: string) => void;
  /** Empty where Sleeper doesn't know the name typed. */
  readonly user: string;
  readonly known: readonly SleeperUserLeague[];
  readonly onProblem: (problem: Problem | null) => void;
  readonly onSleeper: (choice: LeagueChoice) => void;
  readonly yahoo: boolean;
}): JSX.Element {
  const { link } = props;
  return (
    <details class="otl-more otl-paste" open={props.open ? true : undefined}>
      <summary>Use a league link instead</summary>
      <form
        class="otl-find"
        onSubmit={(event) => {
          event.preventDefault();
          const leagueId = leagueIdFromInput(link);
          if (leagueId === null) {
            const pasted = whatWasPasted(link);
            props.onProblem(
              props.yahoo && pasted === "yahoo"
                ? YAHOO_PASTED_ON
                : (otherPlatform(pasted) ?? {
                    message: "Paste a Sleeper league link or its number.",
                  }),
            );
          } else if (!validUsername(props.user)) {
            props.onProblem(null);
            props.onTeams(leagueId);
          } else {
            props.onProblem(null);
            const username = props.user.trim();
            const name = props.known.find((l) => l.leagueId === leagueId)?.name;
            props.onSleeper(
              name === undefined ? { leagueId, username } : { leagueId, username, name },
            );
          }
        }}
      >
        <label>
          Sleeper league link or number
          <input
            inputMode="url"
            autocomplete="off"
            maxLength={200}
            placeholder="sleeper.com/leagues/…"
            value={link}
            onInput={(event) => props.onLink((event.target as HTMLInputElement).value)}
          />
        </label>
        <button type="submit" class="ot-btn">
          Use this league
        </button>
      </form>
    </details>
  );
}

/** Why the list is empty at this time of year, and where to go meanwhile. */
function NoLeagues(props: { readonly user: string; readonly now: number }): JSX.Element {
  const { message, links } = noLeaguesYet(props.user, props.now);
  return (
    <div class="ots-status otl-none">
      <p>{message}</p>
      <p>
        {links.map((link, index) => (
          <Fragment key={link.href}>
            {index > 0 && <span aria-hidden="true"> · </span>}
            <a href={link.href}>{link.label}</a>
          </Fragment>
        ))}
      </p>
    </div>
  );
}

function LeagueList(props: {
  readonly user: string;
  readonly now: number;
  readonly leagues: readonly SleeperUserLeague[];
  readonly current: string | null;
  readonly onPick: (league: SleeperUserLeague) => void;
}): JSX.Element {
  if (props.leagues.length === 0) {
    return <NoLeagues user={props.user} now={props.now} />;
  }
  const now = props.leagues.filter((league) => !league.lastSeason);
  const last = props.leagues.filter((league) => league.lastSeason);
  const next = Number(last[0]?.season) + 1;
  return (
    <>
      {last.length === 0 && <SeasonIsOver leagues={now} />}
      {now.length > 0 && <Rows {...props} leagues={now} label="Your Sleeper leagues" />}
      {last.length > 0 && now.length > 0 && <h3 class="otl-last-season">Last season</h3>}
      {last.length > 0 && now.length === 0 && (
        <p class="otl-note">
          Not renewed{Number.isFinite(next) ? ` for ${next}` : ""} yet. Here is last season.
        </p>
      )}
      {last.length > 0 && <Rows {...props} leagues={last} label="Last season's Sleeper leagues" />}
    </>
  );
}

/** Said above a list in which every league has finished (after Sleeper moves on to the
 * new year they are "last season", and the list says so itself). */
function SeasonIsOver(props: {
  readonly leagues: readonly SleeperUserLeague[];
}): JSX.Element | null {
  if (props.leagues.some((league) => league.status !== "complete")) return null;
  const season = props.leagues[0]?.season;
  return (
    <p class="otl-note">
      <strong>
        The {season === null || season === undefined ? "" : `${season} `}season is over.
      </strong>{" "}
      Open your league to see how it went. Next season's league shows up here once it is renewed.
    </p>
  );
}

/** One season's leagues, each a tap. */
function Rows(props: {
  readonly leagues: readonly SleeperUserLeague[];
  readonly label: string;
  readonly current: string | null;
  readonly onPick: (league: SleeperUserLeague) => void;
}): JSX.Element {
  return (
    <ul class="otl-leagues" aria-label={props.label}>
      {props.leagues.map((league, index) => (
        <li key={league.leagueId}>
          <button
            type="button"
            aria-pressed={league.leagueId === props.current}
            onClick={() => props.onPick(league)}
          >
            <TeamDisc team={index + 1} name={league.name} plain />
            <span class="otl-team-words">
              <span class="otl-league-name">{league.name}</span>
              <span class="otl-league-meta">{teamsText(league)}</span>
            </span>
            <Icon name="chevron-right" />
          </button>
        </li>
      ))}
    </ul>
  );
}

/** The league's own name with its season, or "League 12345 (2026)" while it isn't known. */
export function espnLeagueLabel(league: EspnLeagueKept, name?: string): string {
  // The server keeps the league's own name after the practice copy is gone (#1616).
  return `${name ?? league.name ?? `League ${league.leagueId}`} (${league.season})`;
}

/** The names of the person's ESPN leagues, asked for once there is a league to name (so a
 * page without one asks nothing, and the lineup is never kept waiting). */
function useEspnNames(
  props: Pick<ChooserProps, "serverUrl" | "fetch" | "token" | "storage">,
  wanted: boolean,
): ReadonlyMap<string, string> {
  const { serverUrl, fetch, token, storage } = props;
  const [names, setNames] = useState<ReadonlyMap<string, string>>(new Map());
  useEffect(() => {
    if (!wanted) return undefined;
    let live = true;
    void loadEspnNames(fetch, serverUrl, token).then((found) => {
      if (!live) return;
      keepEspnLeagues(
        storage,
        Array.from(found, ([id, name]) => ({ id, name })),
      );
      setNames(found);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, wanted]);
  return names;
}

/** The line a person on a keyboard waits on. */
const LookingFor = (props: { readonly site: string }): JSX.Element => (
  <p class="ots-status" data-loading tabIndex={-1}>
    Looking for your {props.site} leagues…
  </p>
);

/** "Draft August 30, 7:00 PM" for a league that hasn't drafted. A day past, on a draft
 * that has not begun, is no longer a date. */
function draftLine(league: ListedEspnLeague, now: (() => number) | undefined): string {
  const at = league.draftAt ?? null;
  if (at === null || at < (now ?? Date.now)() - 86_400_000) return "No draft date yet";
  const when = new Date(at);
  const day = when.toLocaleDateString("en-US", { month: "long", day: "numeric" });
  const time = when.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  return `Draft ${day}, ${time}`;
}

/** The ESPN leagues the extension sent, each a tap. */
function EspnList(
  props: ChooserProps & {
    readonly leagues: readonly ListedEspnLeague[];
    readonly names: ReturnType<typeof useEspnNames>;
  },
): JSX.Element {
  const { storage, names, start = false } = props;
  const nameFor = (id: string): string | undefined =>
    names.get(id) ?? keptEspnLeague(storage, id)?.name;
  const kept = storage.getItem(ESPN_CHOICE_KEY);
  const shown = props.leagues.find((l) => l.leagueId === kept) ?? props.leagues[0];
  return (
    <ul class="otl-leagues" aria-label="Your ESPN leagues">
      {props.leagues.map((league, index) => (
        <li key={league.leagueId}>
          <button
            type="button"
            aria-pressed={!start && league.leagueId === shown?.leagueId}
            onClick={() => props.onEspn(league.leagueId)}
          >
            <TeamDisc team={index + 1} name={nameFor(league.leagueId) ?? "League"} plain />
            <span class="otl-team-words">
              <span class="otl-league-name">
                {espnLeagueLabel(league, nameFor(league.leagueId))}
              </span>
              {league.teams === null ? null : (
                <span class="otl-league-meta">{league.teams} teams</span>
              )}
              {league.drafted === false && (
                <span class="otl-league-meta">{draftLine(league, props.now)}</span>
              )}
            </span>
            <Icon name="chevron-right" />
          </button>
          <OldRead
            readAt={league.readAt}
            now={props.now}
            ended={league.seasonOver ? league.season : undefined}
          />
        </li>
      ))}
    </ul>
  );
}

function EspnChooser(props: ChooserProps): JSX.Element {
  const { serverUrl, fetch, token, storage, start = false } = props;
  const [leagues, setLeagues] = useState<LoadedLeagues | null>(null);
  const [attempt, setAttempt] = useState(0);
  const byItself = useRef(false);
  const names = useEspnNames(props, leagues?.kind === "ok" && leagues.leagues.length > 0);
  useEffect(() => {
    let live = true;
    // Looking again leaves the start page's steps where they are.
    setLeagues((was) => (start && was?.kind === "ok" ? was : null));
    void loadListedEspn(fetch, serverUrl, token).then((result) => {
      if (!live) return;
      rememberEspnLeagues(storage, result, token);
      if (result.kind === "ok" && opensAllEspn(props, result.leagues)) return;
      const [only, second] = start && result.kind === "ok" ? result.leagues : [];
      if (only !== undefined && second === undefined) props.onEspn(only.leagueId, true);
      // Nobody asked: a look that failed leaves the steps, and the next one comes soon.
      else if (byItself.current && result.kind !== "ok") return;
      else setLeagues(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, attempt]);
  const foot = start ? <NoLeagueYet /> : null;
  if (leagues === null)
    return (
      <>
        <LookingFor site="ESPN" />
        {foot}
      </>
    );
  if (leagues.kind === "needs-key")
    return (
      <>
        <KeyForm wrongKey={leagues.wrongKey} onKey={props.onKey} />
        {foot}
      </>
    );
  if (leagues.kind === "problem" || leagues.kind === "stale") {
    return (
      <>
        <p class="otd-problem" role="alert">
          {leagues.message}
        </p>
        <AgainButton what="ESPN leagues" onClick={() => setAttempt((n) => n + 1)} />
        {foot}
      </>
    );
  }
  const look = (quiet = false): void => {
    byItself.current = quiet;
    setAttempt((n) => n + 1);
  };
  // Someone who has had a league here has the extension: they see the last step alone.
  const returning = keptEspnLeagues(storage).length > 0;
  if (leagues.leagues.length === 0)
    return <NoEspnLeagues {...props} returning={returning} onLook={look} />;
  return (
    <>
      <EspnList {...props} leagues={leagues.leagues} names={names} />
      {foot}
    </>
  );
}

function NoEspnRead({ returning }: { readonly returning: boolean }): JSX.Element {
  const has = useHasExtension();
  const what = returning ? "What we read from ESPN has expired" : "No ESPN league yet";
  return (
    <>
      {has
        ? `${what}.`
        : `${what}: open your league on ESPN in a browser where the Handcuff extension is signed in.`}
      <GetExtension /> Or <a href="/app/sample/">walk through a sample league</a>.
    </>
  );
}

/** No ESPN league of this season has been sent here yet. */
function NoEspnLeagues(
  props: ChooserProps & {
    readonly returning: boolean;
    readonly onLook: (byItself?: boolean) => void;
  },
): JSX.Element {
  const { returning } = props;
  const lastLeague = props.storage.getItem(ESPN_CHOICE_KEY);
  const now = (props.now ?? Date.now)();
  if (props.start === true)
    return (
      <>
        <EspnSteps returning={returning} onLook={props.onLook} lastLeague={lastLeague} now={now} />
        <NotNow />
      </>
    );
  return (
    <>
      <p class="ots-status">
        <NoEspnRead returning={returning} />
      </p>
      <NotRenewed leagueId={lastLeague} now={now} />
      <button type="button" class="ot-btn" onClick={() => props.onLook()}>
        Look again
      </button>
    </>
  );
}

/** A quiet line for an ESPN read more than a week old (kept for weeks before a draft). */
export function OldRead(props: {
  readonly readAt: string;
  readonly now?: (() => number) | undefined;
  /** The season of a finished league: there is nothing left to read of it. */
  readonly ended?: number | undefined;
}): JSX.Element | null {
  const text = oldReadText(props.readAt, (props.now ?? Date.now)(), props.ended);
  return text === "" ? null : <span class="otl-old-read">{text}</span>;
}

const foundNone = (found: LoadedUserLeagues | null): boolean =>
  found !== null && (found.kind !== "ok" || found.leagues.length === 0);

/** A league's name for the bar, and the quiet line beside it. */
type BarWords = readonly [title: string, where: string];

function sleeperWords(choice: LeagueChoice | null, storage: ChooserProps["storage"]): BarWords {
  const username = shownUser(storage, choice?.username ?? "");
  const where = username === "" ? "Sleeper" : `Sleeper · ${username}`;
  return [choice?.name ?? "Your Sleeper league", where];
}

/** Where the server no longer has the league, what this browser last knew of it (#1455). */
function espnWords(
  espn: EspnLeagueKept | null,
  names: ReadonlyMap<string, string>,
  storage: TextStore,
): BarWords {
  const kept = keptEspnLeague(storage, espn?.leagueId ?? storage.getItem(ESPN_CHOICE_KEY));
  if (espn === null) {
    const where = kept?.season === undefined ? "ESPN" : `ESPN · ${kept.season}`;
    return [kept?.name ?? "Your ESPN league", where];
  }
  const name = names.get(espn.leagueId) ?? kept?.name ?? espnLeagueLabel(espn);
  return [name, `ESPN · ${espn.season}`];
}

/** How many defender spots the chosen Sleeper league starts (0 for any other, and while
 * the server hasn't said). */
function useDefenders(props: ChooserProps): number {
  const { serverUrl, fetch, token, platform } = props;
  const leagueId = platform === "sleeper" ? props.choice?.leagueId : undefined;
  const [found, setFound] = useState({ leagueId, spots: 0 });
  useEffect(() => {
    if (leagueId === undefined) return undefined;
    let live = true;
    void loadSleeperKind(fetch, serverUrl, token, leagueId).then((kind) => {
      if (live) setFound({ leagueId, spots: kind?.defenders ?? 0 });
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, leagueId]);
  return found.leagueId === leagueId ? found.spots : 0;
}

/** The two buttons that open the leagues: a phone shows one and a computer the other.
 * Closing puts the focus back where it was opened from; the hidden one doesn't take it. */
function useOpeners(open: boolean): {
  readonly button: RefObject<HTMLButtonElement | null>;
  readonly headpick: RefObject<HTMLButtonElement | null>;
} {
  const button = useRef<HTMLButtonElement>(null);
  const headpick = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  useEffect(() => {
    if (wasOpen.current && !open) {
      headpick.current?.focus();
      button.current?.focus();
    }
    wasOpen.current = open;
  }, [open]);
  return { button, headpick };
}

const WARM_MS = 1500;

/** The list's own script comes a moment after the page, so the first tap finds it here. */
function useWarmList(): void {
  useEffect(() => {
    const timer = setTimeout(() => void loadLeagueSheet().catch(() => undefined), WARM_MS);
    return () => clearTimeout(timer);
  }, []);
}

/** The chosen ESPN league as the server keeps it, or null while it is read (and on Sleeper). */
function useEspnLeague(props: ChooserProps & { readonly epoch: number }): EspnLeagueKept | null {
  const { serverUrl, fetch, token, storage, platform } = props;
  const [espn, setEspn] = useState<EspnLeagueKept | null>(null);
  useEffect(() => {
    if (platform !== "espn") return undefined;
    let live = true;
    // Another league was chosen: the one before is not named while this one is read.
    setEspn((was) => (was?.leagueId === storage.getItem(ESPN_CHOICE_KEY) ? was : null));
    const chosen = storage.getItem(ESPN_CHOICE_KEY);
    void loadListedEspn(fetch, serverUrl, token, { shown: chosen, quick: true }).then((result) => {
      if (!live || result.kind !== "ok") return;
      const kept = storage.getItem(ESPN_CHOICE_KEY);
      setEspn(result.leagues.find((l) => l.leagueId === kept) ?? result.leagues[0] ?? null);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, storage, platform, props.epoch]);
  return espn;
}

/** A computer keeps the way to all leagues beside "Switch league", so the page's name stands
 * at the same height whether there is one or not. Above the bar and beside the button. */
function useWayToAll(onBack: (() => void) | undefined) {
  const wide = useTwoColumns();
  const back = onBack !== undefined && <Back to="All leagues" onBack={onBack} />;
  return wide ? [false, back] : [back, false];
}

/** The top of every League page: the page's name, which league is being read, and a way
 * to switch. */
export function LeagueBar(
  props: ChooserProps & {
    readonly open: boolean;
    readonly onOpen: (open: boolean) => void;
    /** Changes when the league does (ESPN's choice is in `storage`, not in props). */
    readonly epoch: number;
    /** Opens the page of all leagues; absent for someone in one. */
    readonly onAll?: (() => void) | undefined;
    /** The same, for the line above the tabs: only where it can't push them down. */
    readonly onBack?: (() => void) | undefined;
    /** Lets the phone's Back button close the list. */
    readonly tabHistory?: TabHistory | undefined;
    /** The page's name. */
    readonly children: ComponentChildren;
  },
): JSX.Element {
  const { platform } = props;
  const espn = useEspnLeague(props);
  const names = useEspnNames(props, platform === "espn" && espn !== null);
  const { button, headpick } = useOpeners(props.open);
  useWarmList();
  const defenders = useDefenders(props);
  const [backAbove, backBeside] = useWayToAll(props.onBack);
  const sleeper = platform === "sleeper";
  const [title, where] =
    platform === "espn"
      ? espnWords(espn, names, props.storage)
      : sleeper
        ? sleeperWords(props.choice, props.storage)
        : [props.choice?.name ?? "Your league", siteName(platform)];
  return (
    <section class="otl-bar" aria-label="League">
      {backAbove}
      {/* On a phone: the league's name in the header, in place of the row below. */}
      <button
        ref={headpick}
        type="button"
        class="otl-headpick"
        aria-expanded={props.open}
        aria-controls="otl-chooser"
        aria-label={`${title}. Choose another league`}
        onClick={() => props.onOpen(!props.open)}
      >
        <span data-name={title} />
        <Icon name="chevron-right" size={16} />
      </button>
      <div class="otl-bar-line">
        <div class="otl-bar-text">
          {props.children}
          {/* An ESPN league's name and season take two lines: room for them while they load. */}
          <p style={platform === "espn" && espn === null ? { minHeight: "2lh" } : undefined}>
            <strong>{title}</strong> <span>{where}</span>
          </p>
          {espn !== null && platform === "espn" && (
            <OldRead
              readAt={espn.readAt}
              now={props.now}
              ended={espn.seasonOver ? espn.season : undefined}
            />
          )}
        </div>
        <button
          ref={button}
          type="button"
          class="ot-btn"
          data-switch-league
          aria-expanded={props.open}
          aria-controls="otl-chooser"
          onClick={() => props.onOpen(!props.open)}
        >
          Switch league
        </button>
        {backBeside}
      </div>
      {defenders > 0 && (
        <p class="otl-bar-note" role="note">
          {IDP_NOTICE}
        </p>
      )}
      {props.open && (
        <LeagueSheetLater {...props} button={button.current} onClose={() => props.onOpen(false)} />
      )}
    </section>
  );
}
