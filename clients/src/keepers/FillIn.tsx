/** Your keepers read from your Sleeper league: by one tap where the list is empty and the
 * league is known, or from the fold, where the league and the username can be typed. */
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
import {
  candidatesFromRead,
  leagueIdFrom,
  readLeague,
  type Candidate,
  type Failure,
  type KeeperExtras,
  type KeepersFetch,
} from "./load";
import { knownLeague, knownUser, onEspn, type KnownLeague } from "./known-league";

/** Where a read was asked for, which is where its answer is told. */
type Place = "list" | "fold";

type Said =
  | { readonly kind: "busy" }
  | { readonly kind: "done" | "problem"; readonly text: string }
  /** The list has players of the person's own: they choose. */
  | { readonly kind: "ask"; readonly mine: number; readonly read: number };

export interface LeagueReader {
  readonly said: (place: Place) => Said | null;
  readonly read: (place: Place, id: string, user: string, earlier: number) => void;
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
  const lastRead = useRef<readonly Candidate[] | null>(null);
  const waiting = useRef<(() => void) | null>(null);
  // The keeper rules as they were before a league's own replaced them.
  const before = useRef<KeeperExtras | null>(null);
  // A read's number: an answer for a league left since it was asked is dropped.
  const asked = useRef(0);

  const take = (place: Place, read: LeagueReadOut, id: string, user: string): void => {
    const { storage, setup, extras, onSetup, onCandidates } = now.current;
    try {
      storage.setItem(SLEEPER_USER_KEY, user);
    } catch {
      // The username is only a convenience.
    }
    const [nextSetup, nextExtras] = setupAfterRead(read, id, setup, extras);
    before.current ??= extras;
    saveSetup(storage, nextSetup);
    sendLeagueToLeaguePage(storage);
    onSetup(nextSetup, nextExtras);
    const found = candidatesFromRead(read);
    lastRead.current = found;
    onCandidates(found);
    const size = sizeNote(read.league.leagueTeams ?? read.league.teams);
    setTold({ place, said: { kind: "done", text: `${size}${readSummary(read, found)}` } });
  };

  const read = (place: Place, id: string, user: string, earlier: number): void => {
    if (busy.current) return;
    busy.current = true;
    waiting.current = null;
    setTold({ place, said: { kind: "busy" } });
    const { fetch, serverUrl, token } = now.current;
    const mineAsked = ++asked.current;
    void readLeague(fetch, serverUrl, token, id, user, earlier).then((loaded) => {
      if (mineAsked !== asked.current) return;
      busy.current = false;
      const problem = (text: string): void => setTold({ place, said: { kind: "problem", text } });
      if (loaded.kind === "needs-key") {
        now.current.onKeyProblem(loaded);
        setTold(null);
        return;
      }
      if (loaded.kind === "problem") return void problem(asSentence(loaded.message));
      const found = candidatesFromRead(loaded.value).length;
      if (found === 0) return void problem(nobodyText(loaded.value));
      const mine = now.current.candidates;
      const go = (): void => take(place, loaded.value, id, user.trim());
      if (mine.length === 0 || mine === lastRead.current) return void go();
      waiting.current = go;
      setTold({ place, said: { kind: "ask", mine: mine.length, read: found } });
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

function nobodyText(read: LeagueReadOut): string {
  return read.players.length === 0
    ? "Your team has no players on Sleeper yet, so add them by name."
    : "None of your players has a projection yet, so there is nobody to compare.";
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
  const fill = (to: KnownLeague): void => reader.read("list", to.id, to.user, 0);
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
        {league.name === null ? "From your Sleeper league" : `From ${league.name} on Sleeper`}
      </p>
      {said?.kind === "problem" && (
        <div class="otk-fill-problem">
          <p class="otk-problem" role="alert">
            {said.text}
          </p>
          <button type="button" class="ot-btn" onClick={openFold}>
            Change league or username
          </button>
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
        {mine === 1 ? "him" : "them"} with {read === 1 ? "the one" : `the ${read}`} from Sleeper?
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
}): JSX.Element {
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
  return (
    <details id={FOLD_ID} class="ots-card otk-fold otk-format" open={said !== null}>
      <summary>{foldName(props.empty && known !== null, onEspn(storage, setup))}</summary>
      <div class="otk-grid">
        <TextField label="League link or id" value={league} max={200} onChange={setLeague} />
        <TextField
          label="Your Sleeper username"
          id={USER_ID}
          value={user}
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
  const n = read.players.filter((p) => p.name === null && /^\d+$/.test(p.playerId)).length;
  if (n === 0) return "";
  return n === 1
    ? " 1 of your players has no projection yet, so he isn't listed."
    : ` ${n} of your players have no projection yet, so they aren't listed.`;
}

/** The league and keeper rules a Sleeper read gives, over what is set now. */
function setupAfterRead(
  read: LeagueReadOut,
  id: string,
  setup: LeagueSetup,
  extras: KeeperExtras,
): [LeagueSetup, KeeperExtras] {
  const l = read.league;
  return [
    cleanSetup({ ...setup, ...setupFromSleeper(l, id, read.leagueName) }, setup),
    {
      maxKeepers: l.maxKeepers ?? extras.maxKeepers,
      reversalRound: l.reversalRound,
      linear: l.draftType === "linear",
    },
  ];
}

export function readSummary(read: LeagueReadOut, candidates: readonly Candidate[]): string {
  const unlisted = unlistedLine(read);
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
