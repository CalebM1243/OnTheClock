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
import { Fragment, type ComponentChildren, type JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { EspnLeagueKept, SleeperUserLeague } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { Back } from "./Back";
import { SwitcherLater } from "./more-loader";
import {
  ESPN_CHOICE_KEY,
  LOAD_TIMEOUT_MS,
  leagueIdFromInput,
  loadChoice,
  loadEspnLeagues,
  loadEspnNames,
  loadUserLeagues,
  oldReadText,
  validUsername,
  type LeagueChoice,
  type LeagueFetch,
  type LoadedLeagues,
  type LoadedUserLeagues,
  type Platform,
  rememberEspnLeagues,
} from "./load";
import { Icon } from "../site/Icon";
import { KeyForm } from "../site/KeyForm";
import { TeamDisc } from "../site/TeamDisc";
import { EspnSteps, NotRenewed } from "./EspnSteps";
import { noLeaguesYet, otherPlatform, whatWasPasted, type Problem } from "./pasted";
import { GetExtension } from "../ui/GetExtension";
import { useAccountProbe } from "../site/account-probe";

export interface ChooserProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly onKey: (key: string) => void;
  readonly platform: Platform;
  /** `tapped`: the person pressed that site's button, so the keyboard stays on it. */
  readonly onPlatform: (platform: Platform, tapped?: boolean) => void;
  /** The Sleeper league in use, if any. */
  readonly choice: LeagueChoice | null;
  readonly onSleeper: (choice: LeagueChoice) => void;
  readonly onEspn: (leagueId: string) => void;
  /** A site's list of leagues came back, with this many still being played. `true`: the
   * page of all leagues opens instead, so nothing is to be listed or picked here. */
  readonly onListed?: (site: Platform, playing: number) => boolean;
  /** The Sleeper username typed before, kept so a trip to sign in doesn't lose it. */
  readonly savedUser?: string | undefined;
  readonly onUserTyped?: (user: string) => void;
  /** The clock (tests move it). */
  readonly now?: () => number;
  /** The first choice, on the start page: the two sites are two cards with what each needs,
   * a found username folds away, and a person's only league opens by itself. */
  readonly start?: boolean;
}

const SITES = {
  sleeper: { name: "Sleeper", needs: "Just your username" },
  espn: { name: "ESPN", needs: "Set up once on a computer" },
} as const;

function Platforms(props: ChooserProps): JSX.Element {
  return (
    <div
      class={props.start === true ? "otl-sites" : "otl-platforms"}
      role="group"
      aria-label="Platform"
    >
      {(["sleeper", "espn"] as const).map((name) => (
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

/** The chooser: platform switch, then the platform's list. */
export function LeagueChooser(props: ChooserProps): JSX.Element {
  return (
    <div class="otl-chooser">
      <Platforms {...props} />
      {props.platform === "sleeper" ? <SleeperChooser {...props} /> : <EspnChooser {...props} />}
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
  return [teams, league.guillotine ? "guillotine" : "", stage].filter((p) => p !== "").join(" · ");
}

function SleeperChooser(props: ChooserProps): JSX.Element {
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
  return (
    <>
      <FindLeagues
        {...props}
        user={user}
        onUser={typed}
        found={found}
        onFound={setFound}
        onProblem={setProblem}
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
      <PasteLeague
        open={done?.kind !== "needs-key" && foundNone(done)}
        user={user}
        known={done?.kind === "ok" ? done.leagues : []}
        onProblem={setProblem}
        onSleeper={props.onSleeper}
      />
    </>
  );
}

/** Username, "Find my leagues", and what came back: the list, or why there is none. */
function FindLeagues(
  props: ChooserProps & {
    readonly user: string;
    readonly onUser: (user: string) => void;
    readonly found: LoadedUserLeagues | "loading" | null;
    readonly onFound: (found: LoadedUserLeagues | "loading" | null) => void;
    readonly onProblem: (problem: Problem | null) => void;
  },
): JSX.Element {
  const { serverUrl, fetch, token, user, found, onFound, start = false } = props;
  const latest = useRef(0);
  const box = useRef<HTMLInputElement>(null);
  const pick = (league: SleeperUserLeague): void =>
    props.onSleeper({ leagueId: league.leagueId, username: user.trim(), name: league.name });
  const search = (): void => {
    if (!validUsername(user)) {
      props.onProblem({
        message: user.includes("@")
          ? "That's an email, not a username."
          : "Enter your Sleeper username.",
      });
      return;
    }
    props.onProblem(null);
    onFound("loading");
    const mine = ++latest.current;
    void loadUserLeagues(fetch, serverUrl, token, user, LOAD_TIMEOUT_MS, true).then((result) => {
      if (mine !== latest.current) return;
      if (result.kind === "ok" && opensAll(props, result.leagues, user)) return;
      const only = start && result.kind === "ok" ? onlyOne(result.leagues) : null;
      if (only !== null) pick(only);
      else onFound(result);
    });
  };
  const done = found !== null && found !== "loading" ? found : null;
  // With a league already chosen, "Switch league" shows your leagues straight away.
  useEffect(() => {
    if (props.choice !== null) search();
  }, []);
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
      {listed && <FoundFor user={user} onChange={again} />}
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
            maxLength={40}
            value={props.user}
            aria-describedby={props.hint ? "otl-user-hint" : undefined}
            onInput={(event) => props.onUser((event.target as HTMLInputElement).value)}
          />
        </label>
        {props.hint && (
          <small id="otl-user-hint">It's on your Sleeper profile. No password needed.</small>
        )}
      </div>
      <button type="submit" class="ot-btn" data-kind="primary" disabled={props.busy}>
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
    readonly onPick: (league: SleeperUserLeague) => void;
  },
): JSX.Element | null {
  const { answer } = props;
  switch (answer?.kind) {
    case "needs-key":
      return <NeedsSignIn wrongKey={answer.wrongKey} token={props.token} onKey={props.onKey} />;
    case "problem":
      return (
        <p class="otd-problem" role="alert">
          {answer.message}
        </p>
      );
    case "ok":
      return (
        <LeagueList
          user={props.user}
          now={(props.now ?? Date.now)()}
          leagues={answer.leagues}
          current={props.choice?.leagueId ?? null}
          onPick={props.onPick}
        />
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
function FoundFor(props: { readonly user: string; readonly onChange: () => void }): JSX.Element {
  return (
    <p class="otl-found">
      <span>
        Leagues of <strong>{props.user.trim()}</strong>
      </span>
      <button type="button" class="ot-btn" data-kind="quiet" onClick={props.onChange}>
        Not you?
      </button>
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
  readonly onKey: (key: string) => void;
}): JSX.Element {
  const probe = useAccountProbe();
  if (props.token === "" && probe?.google === true && !probe.signedIn) {
    return (
      <p class="ots-status" role="status">
        Sign in above first, then find your leagues.
      </p>
    );
  }
  return <KeyForm wrongKey={props.wrongKey} onKey={props.onKey} />;
}

/** The league link: for a league the list does not show, or when it is down. Under
 * a fold, so the page asks one thing at a time; open at once when the search failed. */
function PasteLeague(props: {
  readonly open: boolean;
  readonly user: string;
  readonly known: readonly SleeperUserLeague[];
  readonly onProblem: (problem: Problem | null) => void;
  readonly onSleeper: (choice: LeagueChoice) => void;
}): JSX.Element {
  const [link, setLink] = useState("");
  return (
    <details class="otl-more otl-paste" open={props.open ? true : undefined}>
      <summary>Use a league link instead</summary>
      <form
        class="otl-find"
        onSubmit={(event) => {
          event.preventDefault();
          const leagueId = leagueIdFromInput(link);
          if (leagueId === null) {
            props.onProblem(
              otherPlatform(whatWasPasted(link)) ?? {
                message: "Paste a Sleeper league link or its number.",
              },
            );
          } else if (!validUsername(props.user)) {
            props.onProblem({ message: "Enter your Sleeper username above." });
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
            onInput={(event) => setLink((event.target as HTMLInputElement).value)}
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
            <TeamDisc team={index + 1} name={league.name} />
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
  props: Pick<ChooserProps, "serverUrl" | "fetch" | "token">,
  wanted: boolean,
): ReadonlyMap<string, string> {
  const { serverUrl, fetch, token } = props;
  const [names, setNames] = useState<ReadonlyMap<string, string>>(new Map());
  useEffect(() => {
    if (!wanted) return undefined;
    let live = true;
    void loadEspnNames(fetch, serverUrl, token).then((found) => {
      if (live) setNames(found);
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

function EspnChooser(props: ChooserProps): JSX.Element {
  const { serverUrl, fetch, token, storage, start = false } = props;
  const [leagues, setLeagues] = useState<LoadedLeagues | null>(null);
  const [attempt, setAttempt] = useState(0);
  const names = useEspnNames(props, leagues?.kind === "ok" && leagues.leagues.length > 0);
  useEffect(() => {
    let live = true;
    // Looking again leaves the start page's steps where they are.
    setLeagues((was) => (start && was?.kind === "ok" ? was : null));
    void loadEspnLeagues(fetch, serverUrl, token).then((result) => {
      if (!live) return;
      rememberEspnLeagues(storage, result, token);
      if (result.kind === "ok" && opensAllEspn(props, result.leagues)) return;
      const [only, second] = start && result.kind === "ok" ? result.leagues : [];
      if (only !== undefined && second === undefined) props.onEspn(only.leagueId);
      else setLeagues(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, attempt]);
  if (leagues === null) return <LookingFor site="ESPN" />;
  if (leagues.kind === "needs-key")
    return <KeyForm wrongKey={leagues.wrongKey} onKey={props.onKey} />;
  if (leagues.kind === "problem" || leagues.kind === "stale") {
    return (
      <>
        <p class="otd-problem" role="alert">
          {leagues.message}
        </p>
        <AgainButton what="ESPN leagues" onClick={() => setAttempt((n) => n + 1)} />
      </>
    );
  }
  if (leagues.leagues.length === 0)
    return <NoEspnLeagues {...props} onLook={() => setAttempt((n) => n + 1)} />;
  const kept = storage.getItem(ESPN_CHOICE_KEY);
  const shown = leagues.leagues.find((l) => l.leagueId === kept) ?? leagues.leagues[0];
  return (
    <ul class="otl-leagues" aria-label="Your ESPN leagues">
      {leagues.leagues.map((league, index) => (
        <li key={league.leagueId}>
          <button
            type="button"
            aria-pressed={!start && league.leagueId === shown?.leagueId}
            onClick={() => props.onEspn(league.leagueId)}
          >
            <TeamDisc team={index + 1} name={names.get(league.leagueId) ?? "League"} />
            <span class="otl-team-words">
              <span class="otl-league-name">
                {espnLeagueLabel(league, names.get(league.leagueId))}
              </span>
              {league.teams === null ? null : (
                <span class="otl-league-meta">{league.teams} teams</span>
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

/** No ESPN league of this season has been sent here yet. */
function NoEspnLeagues(props: ChooserProps & { readonly onLook: () => void }): JSX.Element {
  const lastLeague = props.storage.getItem(ESPN_CHOICE_KEY);
  const now = (props.now ?? Date.now)();
  if (props.start === true)
    return <EspnSteps onLook={props.onLook} lastLeague={lastLeague} now={now} />;
  return (
    <>
      <p class="ots-status">
        No ESPN league yet: open your league on ESPN in a browser where the Handcuff extension is
        signed in.
        <GetExtension />
      </p>
      <NotRenewed leagueId={lastLeague} now={now} />
      <button type="button" class="ot-btn" onClick={props.onLook}>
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

/** The first way to switch for someone in two leagues or more: all of them on one page. */
function AllEntry(props: { readonly onOpen: () => void }): JSX.Element {
  return (
    <ul class="otl-leagues otl-every">
      <li>
        <button type="button" onClick={props.onOpen}>
          <span class="otl-menu-tile">
            <Icon name="list-ordered" size={22} />
          </span>
          <span class="otl-team-words">
            <span class="otl-league-name">All your leagues</span>
            <span class="otl-league-meta">What each one needs this week</span>
          </span>
          <Icon name="chevron-right" />
        </button>
      </li>
    </ul>
  );
}

/** A league's name for the bar, and the quiet line beside it. */
type BarWords = readonly [title: string, where: string];

function sleeperWords(choice: LeagueChoice | null): BarWords {
  const username = choice?.username ?? "";
  const where = username === "" ? "Sleeper" : `Sleeper · ${username}`;
  return [choice?.name ?? "Your Sleeper league", where];
}

function espnWords(espn: EspnLeagueKept | null, names: ReadonlyMap<string, string>): BarWords {
  if (espn === null) return ["Your ESPN league", "ESPN"];
  return [names.get(espn.leagueId) ?? espnLeagueLabel(espn), `ESPN · ${espn.season}`];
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
    /** The page's name. */
    readonly children: ComponentChildren;
  },
): JSX.Element {
  const { serverUrl, fetch, token, storage, platform } = props;
  const [espn, setEspn] = useState<EspnLeagueKept | null>(null);
  useEffect(() => {
    if (platform !== "espn") return undefined;
    let live = true;
    // Another league was chosen: the one before is not named while this one is read.
    setEspn((was) => (was?.leagueId === storage.getItem(ESPN_CHOICE_KEY) ? was : null));
    void loadEspnLeagues(fetch, serverUrl, token).then((result) => {
      if (!live || result.kind !== "ok") return;
      const kept = storage.getItem(ESPN_CHOICE_KEY);
      setEspn(result.leagues.find((l) => l.leagueId === kept) ?? result.leagues[0] ?? null);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, storage, platform, props.epoch]);
  const names = useEspnNames(props, platform === "espn" && espn !== null);
  const button = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  useEffect(() => {
    // Closing puts the focus back where it was opened from.
    if (wasOpen.current && !props.open) button.current?.focus();
    wasOpen.current = props.open;
  }, [props.open]);
  const sleeper = platform === "sleeper";
  const [title, where] = sleeper ? sleeperWords(props.choice) : espnWords(espn, names);
  return (
    <section class="otl-bar" aria-label="League">
      {props.onAll !== undefined && <Back to="All leagues" onBack={props.onAll} />}
      <div class="otl-bar-line">
        <div class="otl-bar-text">
          {props.children}
          <p>
            <strong>{title}</strong> <span>{where}</span>
          </p>
          {espn !== null && !sleeper && (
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
      </div>
      {props.open && (
        <div
          id="otl-chooser"
          class="ots-card"
          onKeyDown={(event) => {
            if (event.key === "Escape") props.onOpen(false);
          }}
        >
          {props.onAll !== undefined && <AllEntry onOpen={props.onAll} />}
          <SwitcherLater {...props} />
        </div>
      )}
    </section>
  );
}
