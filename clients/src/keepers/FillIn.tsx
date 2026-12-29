/** Your keepers read from your Sleeper league: by one tap where the list is empty and the
 * league is known, or from the fold, where the league and the username can be typed. */
import { isSleeperId } from "../site/sleeper-id";
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { LeagueReadOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { sendLeagueToLeaguePage, SLEEPER_USER_KEY } from "../site/league-link";
import {
  cleanSetup,
  saveSetup,
  setupFromSleeper,
  sizeNote,
  type LeagueSetup,
} from "../site/league-setup";
import { EspnFill, type EspnAsk } from "./EspnFill";
import { NumberField, TextField } from "./fields";
import { leagueIdFrom, readLeague, type Failure, type KeepersFetch } from "./ask";
import { candidatesFromRead, readYahooKeepers, type Candidate, type KeeperExtras } from "./load";
import { rememberRead } from "../site/last-read";
import { YAHOO_CONNECT_PAGE } from "../site/problem-words";
import { knownLeague, knownUser, onEspn, type KnownLeague } from "./known-league";

/** Where a read was asked for, which is where its answer is told. */
type Place = "list" | "fold";

type Said =
  | { readonly kind: "busy" }
  | { readonly kind: "done" | "problem"; readonly text: string; readonly connect?: boolean }
  /** The list has players of the person's own: they choose. */
  | {
      readonly kind: "ask";
      readonly mine: number;
      readonly read: number;
      readonly site: KnownLeague["site"];
    };

export interface LeagueReader {
  /** The "rounds earlier" rule of the last read asked for. */
  readonly earlier: number;
  readonly said: (place: Place) => Said | null;
  readonly read: (
    place: Place,
    id: string,
    user: string,
    earlier: number,
    site?: KnownLeague["site"],
  ) => void;
  /** The answer to "replace them?". */
  readonly answer: (replace: boolean) => void;
  /** "Your league" was changed: what was read from the one before goes with it. */
  readonly leave: (setup: LeagueSetup) => void;
}

interface ReaderProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: KeepersFetch;
  readonly token: string;
  readonly setup: LeagueSetup;
  readonly extras: KeeperExtras;
  readonly candidates: readonly Candidate[];
  readonly onSetup: (setup: LeagueSetup, extras: KeeperExtras) => void;
  /** The league or its settings changed in the bar. */
  readonly onLeague: (setup: LeagueSetup) => void;
  readonly onCandidates: (candidates: readonly Candidate[]) => void;
  readonly onKeyProblem: (failure: Failure | null) => void;
}

/** One read at a time, wherever it was asked for; players the person typed (or changed)
 * are only replaced when they say so. */
export function useLeagueReader(props: ReaderProps): LeagueReader {
  const [told, setTold] = useState<{ place: Place; said: Said } | null>(null);
  // What the page holds when the answer arrives, not when it was asked for.
  const now = useRef(props);
  now.current = props;
  const busy = useRef(false);
  const [rule, setRule] = useState(0);
  const lastRead = useRef<readonly Candidate[] | null>(null);
  const waiting = useRef<(() => void) | null>(null);
  // The keeper rules as they were before a league's own replaced them.
  const before = useRef<KeeperExtras | null>(null);
  // A read's number: an answer for a league left since it was asked is dropped.
  const asked = useRef(0);

  const take = (place: Place, got: Got): void => {
    before.current ??= now.current.extras;
    const [found, text] = takeRead(now.current, got);
    lastRead.current = found;
    setTold({ place, said: { kind: "done", text } });
  };

  const read: LeagueReader["read"] = (place, id, user, earlier, site = "sleeper") => {
    if (busy.current) return;
    busy.current = true;
    waiting.current = null;
    setRule(earlier);
    setTold({ place, said: { kind: "busy" } });
    const { fetch, serverUrl, token } = now.current;
    const mineAsked = ++asked.current;
    const reading =
      site === "yahoo"
        ? readYahooKeepers(fetch, serverUrl, token, id)
        : readLeague(fetch, serverUrl, token, id, user, earlier);
    void reading.then((loaded) => {
      if (mineAsked !== asked.current) return;
      busy.current = false;
      const problem = (text: string, connect = false): void =>
        setTold({ place, said: { kind: "problem", text, connect } });
      if (loaded.kind === "needs-key") {
        now.current.onKeyProblem(loaded);
        setTold(null);
        return;
      }
      if (loaded.kind === "problem") {
        const why = asSentence(loaded.message);
        const byHand = site === "yahoo" ? " Or add your players by name." : "";
        return void problem(`${why}${byHand}`, loaded.connect === true);
      }
      const found = candidatesFromRead(loaded.value).length;
      if (found === 0) return void problem(nobodyText(loaded.value, site));
      const mine = now.current.candidates;
      const go = (): void => take(place, { read: loaded.value, id, user: user.trim(), site });
      if (mine.length === 0 || mine === lastRead.current) return void go();
      waiting.current = go;
      setTold({ place, said: { kind: "ask", mine: mine.length, read: found, site } });
    });
  };

  const leave = (next: LeagueSetup): void => {
    const { setup, candidates, onLeague, onSetup, onCandidates } = now.current;
    if (leagueKey(next) === leagueKey(setup)) return void onLeague(next);
    asked.current += 1;
    busy.current = false;
    waiting.current = null;
    setTold(null);
    // Players typed by hand stay: they are the person's own, not the old league's.
    if (cameFrom(candidates, lastRead.current)) onCandidates([]);
    lastRead.current = null;
    const rules = before.current;
    before.current = null;
    if (rules === null) onLeague(next);
    else onSetup(next, rules);
  };

  return {
    earlier: rule,
    leave,
    said: (place) => (told?.place === place ? told.said : null),
    read,
    answer: (replace) => {
      const go = waiting.current;
      waiting.current = null;
      if (replace && go !== null) go();
      else setTold(null);
    },
  };
}

/** A read of a league that found players, and how it was asked for. */
interface Got {
  readonly read: LeagueReadOut;
  readonly id: string;
  readonly user: string;
  readonly site: KnownLeague["site"];
}

/** Put a read on the page; the players found and what to say of them. */
function takeRead(props: ReaderProps, { read, id, user, site }: Got): [Candidate[], string] {
  const { storage, setup, extras, onSetup, onCandidates } = props;
  const patch = patchOf(read, id, site);
  if (site === "sleeper") {
    try {
      storage.setItem(SLEEPER_USER_KEY, user);
    } catch {
      // The username is only a convenience.
    }
  } else {
    // What Yahoo gave, so a later read can bring a draft spot set since (last-read.ts).
    rememberRead(storage, patch, read.league.drafted);
  }
  const [nextSetup, nextExtras] = setupAfterRead(read, patch, setup, extras);
  saveSetup(storage, nextSetup);
  sendLeagueToLeaguePage(storage);
  onSetup(nextSetup, nextExtras);
  const found = candidatesFromRead(read);
  onCandidates(found);
  const size = sizeNote(read.league.leagueTeams ?? read.league.teams);
  return [found, `${size}${readSummary(read, found, site)}`];
}

function leagueKey({ source }: LeagueSetup): string {
  return source.kind === "typed" ? "typed" : `${source.kind} ${source.id}`;
}

/** Whether the list is what was read, players since changed or added included. */
function cameFrom(list: readonly Candidate[], read: readonly Candidate[] | null): boolean {
  const ids = new Set(read?.map((c) => c.playerId));
  return list.some((c) => ids.has(c.playerId));
}

/** The server's refusals start small and end open: here they stand alone. */
function asSentence(text: string): string {
  const start = text.charAt(0).toUpperCase() + text.slice(1);
  return /[.!?]$/.test(start) ? start : `${start}.`;
}

const SITE_NAME = { sleeper: "Sleeper", yahoo: "Yahoo" } as const;

function nobodyText(read: LeagueReadOut, site: KnownLeague["site"]): string {
  if (read.players.length === 0) {
    const add = site === "yahoo" ? "Add your players by name." : "so add them by name.";
    const none = `Your team has no players on ${SITE_NAME[site]} yet`;
    return site === "yahoo" ? `${none}. ${add}` : `${none}, ${add}`;
  }
  return "None of your players has a projection yet, so there is nobody to compare.";
}

const FOLD_ID = "otk-read";
const USER_ID = "otk-read-user";

/** Opens the fold at the username, to put right what could not be read. */
function openFold(): void {
  const fold = document.getElementById(FOLD_ID);
  if (fold instanceof HTMLDetailsElement) fold.open = true;
  document.getElementById(USER_ID)?.focus();
}

/** Over an empty list, when the league is known: one tap reads the person's players.
 * `now`: the link that opened the page asked for it already. */
export function FillIn(props: {
  readonly storage: TextStore;
  readonly setup: LeagueSetup;
  readonly reader: LeagueReader;
  readonly empty: boolean;
  readonly now: boolean;
  readonly espn: EspnAsk;
}): JSX.Element | null {
  const { reader, empty } = props;
  const league = knownLeague(props.storage, props.setup);
  const said = reader.said("list");
  const fill = (to: KnownLeague): void => reader.read("list", to.id, to.user, 0, to.site);
  const tapped = useRef(false);
  const note = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (props.now && empty && league !== null) fill(league);
    // Only on opening: the link doesn't change.
  }, []);
  useEffect(() => {
    // The button that was tapped is gone: the reader goes on from what it did.
    if (said?.kind === "done" && tapped.current) note.current?.focus();
    if (said?.kind !== "busy") tapped.current = false;
  }, [said?.kind]);
  if (!empty) {
    if (said === null || said.kind === "problem") return null;
    if (said.kind === "ask") return <Replace said={said} reader={reader} />;
    return (
      <p class="otl-note otk-filled" role="status" tabIndex={-1} ref={note}>
        {said.kind === "busy" ? "Reading your players…" : said.text}
      </p>
    );
  }
  if (league === null) {
    const { storage, setup, now, espn } = props;
    return <EspnFill {...espn} storage={storage} setup={setup} now={now} />;
  }
  return (
    <div class="otk-fill">
      <button
        type="button"
        class="ot-btn"
        data-kind="primary"
        aria-describedby="otk-fill-from"
        onClick={() => {
          tapped.current = true;
          fill(league);
        }}
      >
        {said?.kind === "busy" ? "Reading your players…" : "Fill in my players"}
      </button>
      <p id="otk-fill-from" class="otk-fill-from">
        {league.name === null
          ? `From your ${SITE_NAME[league.site]} league`
          : `From ${league.name} on ${SITE_NAME[league.site]}`}
      </p>
      {said?.kind === "problem" && (
        <div class="otk-fill-problem">
          <p class="otk-problem" role="alert">
            {said.text}
          </p>
          {league.site === "sleeper" ? (
            <button type="button" class="ot-btn" onClick={openFold}>
              Change league or username
            </button>
          ) : said.connect === true ? (
            <a class="ot-btn" href={YAHOO_CONNECT_PAGE}>
              Connect Yahoo
            </a>
          ) : null}
        </div>
      )}
    </div>
  );
}

function Replace(props: {
  readonly said: Extract<Said, { kind: "ask" }>;
  readonly reader: LeagueReader;
}): JSX.Element {
  const { mine, read } = props.said;
  return (
    <div class="otk-replace" role="group" aria-labelledby="otk-replace-text">
      <p id="otk-replace-text" role="status">
        Your list already has {mine === 1 ? "a player" : `${mine} players`}. Replace{" "}
        {mine === 1 ? "him" : "them"} with {read === 1 ? "the one" : `the ${read}`} from{" "}
        {SITE_NAME[props.said.site]}?
      </p>
      <button type="button" class="ot-btn" onClick={() => props.reader.answer(true)}>
        Replace my list
      </button>
      <button
        type="button"
        class="ot-btn"
        data-kind="quiet"
        onClick={() => props.reader.answer(false)}
      >
        Keep my list
      </button>
    </div>
  );
}

function FoldSaid(props: { readonly said: Said; readonly reader: LeagueReader }): JSX.Element {
  const { said, reader } = props;
  if (said.kind === "ask") return <Replace said={said} reader={reader} />;
  const problem = said.kind === "problem";
  return (
    <p class={problem ? "otk-problem" : "otl-note"} role={problem ? "alert" : "status"}>
      {said.kind === "busy" ? "Reading your league…" : said.text}
    </p>
  );
}

/** Beside the one-tap button the fold is for what the button can't do. */
const foldName = (beside: boolean, espn: boolean): string => {
  if (espn) return "Read my players from Sleeper instead";
  return beside ? "Use another league or username" : "Read my keepers from Sleeper";
};

/** The same read with everything typed: another league, another name, dearer keepers. */
export function LeagueLoad(props: {
  readonly storage: TextStore;
  readonly setup: LeagueSetup;
  readonly reader: LeagueReader;
  /** Nobody is listed yet: a known league's one-tap button stands over the list. */
  readonly empty: boolean;
}): JSX.Element | null {
  const { storage, setup, reader } = props;
  // The boxes follow the league named in "Your league" until the person types in them.
  const [typed, setLeague] = useState<string | null>(null);
  const [typedUser, setUser] = useState<string | null>(null);
  const [earlier, setEarlier] = useState(0);
  const known = knownLeague(storage, setup);
  const league = typed ?? known?.id ?? (setup.source.kind === "sleeper" ? setup.source.id : "");
  const user = typedUser ?? known?.user ?? knownUser(storage, null);
  const id = leagueIdFrom(league);
  const said = reader.said("fold");
  // A Yahoo league is read by the button over the list: no Sleeper boxes for it.
  if (known?.site === "yahoo" || setup.source.kind === "yahoo") return null;
  return (
    <details id={FOLD_ID} class="ots-card otk-fold otk-format" open={said !== null}>
      <summary>{foldName(props.empty && known !== null, onEspn(storage, setup))}</summary>
      <div class="otk-grid">
        <TextField label="League link or id" value={league} max={200} onChange={setLeague} />
        <TextField
          label="Your Sleeper username"
          id={USER_ID}
          value={isSleeperId(user) ? "" : user}
          max={40}
          onChange={setUser}
        />
        <NumberField
          label="Keepers cost rounds earlier"
          value={earlier}
          min={0}
          max={5}
          onChange={setEarlier}
        />
      </div>
      <button
        type="button"
        class="ot-btn"
        data-kind="primary"
        disabled={id === null || user.trim() === ""}
        onClick={() => {
          if (id !== null) reader.read("fold", id, user, earlier);
        }}
      >
        Read my league
      </button>
      {said !== null && <FoldSaid said={said} reader={reader} />}
    </details>
  );
}

/** How many of your players the list leaves out for want of a projection, said (#1456).
 * Defenses (their ids are team codes, not numbers) are left as before. */
function unlistedLine(read: LeagueReadOut): string {
  // A number is Sleeper's id, "yahoo:" one only Yahoo knows; a team code is a defense.
  const n = read.players.filter(
    (p) => p.name === null && /^(?:yahoo:)?\d+$/.test(p.playerId),
  ).length;
  if (n === 0) return "";
  return n === 1
    ? " 1 of your players has no projection yet, so he isn't listed."
    : ` ${n} of your players have no projection yet, so they aren't listed.`;
}

/** The setup a read of a Sleeper or Yahoo league gives. */
function patchOf(read: LeagueReadOut, id: string, site: KnownLeague["site"]): Partial<LeagueSetup> {
  const patch = setupFromSleeper(read.league, id, read.leagueName);
  if (site === "sleeper") return patch;
  const name = (read.leagueName ?? "").trim().slice(0, 60);
  return { ...patch, source: name === "" ? { kind: "yahoo", id } : { kind: "yahoo", id, name } };
}

/** The league and keeper rules a read gives, over what is set now. */
function setupAfterRead(
  read: LeagueReadOut,
  patch: Partial<LeagueSetup>,
  setup: LeagueSetup,
  extras: KeeperExtras,
): [LeagueSetup, KeeperExtras] {
  const l = read.league;
  return [
    cleanSetup({ ...setup, ...patch }, setup),
    {
      maxKeepers: l.maxKeepers ?? extras.maxKeepers,
      reversalRound: l.reversalRound,
      linear: l.draftType === "linear",
    },
  ];
}

export function readSummary(
  read: LeagueReadOut,
  candidates: readonly Candidate[],
  site: KnownLeague["site"] = "sleeper",
): string {
  const unlisted = unlistedLine(read);
  if (site === "yahoo" && read.costSeason === null) {
    const cost = read.league.draftType === "auction" ? "price" : "round";
    return `Yahoo doesn't say what a keeper costs, so fill in each ${cost}.${unlisted}`;
  }
  if (read.costSeason === null) {
    return `No finished draft was found for this league, so fill in each cost.${unlisted}`;
  }
  const what = read.league.draftType === "auction" ? "prices" : "rounds";
  const early = read.roundsEarlier;
  const moved = early > 0 ? `, ${early} ${early === 1 ? "round" : "rounds"} earlier` : "";
  const blank = candidates.filter((c) => c.cost === "").length;
  const todo =
    blank === 0
      ? ""
      : blank === 1
        ? " Fill in the empty red box: he was a waiver pickup."
        : ` Fill in the ${blank} empty red boxes: they were waiver pickups.`;
  return `Costs are the ${read.costSeason} draft's ${what}${moved}.${todo}${unlisted}`;
}
