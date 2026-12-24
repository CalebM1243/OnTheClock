/**
 * "Your league": the one place the draft prep pages ask about your league. A line of plain
 * words and Change, which opens the form in the page; the fields are named the same on
 * every page. A league can be filled in from Sleeper (its link and your username) or from
 * an ESPN league the extension read; ESPN's scoring isn't read, so it stays "check this"
 * until the person has looked at it.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { EspnLeagueKept } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { leagueIdFrom, readLeague, type KeepersFetch } from "../keepers/load";
import { currentPath, googleStartHref, useAccountProbe } from "./account-probe";
import { sendLeagueToLeaguePage } from "./league-link";
import { loadChoice, loadEspnLeagues, type LeagueFetch } from "../league/load";
import {
  MAX_TEAMS,
  fitTeams,
  setupFromSleeper,
  sizeNote,
  MIN_TEAMS,
  benchOf,
  cleanSetup,
  loadSetup,
  describeSetup,
  scoringWords,
  flexOf,
  lineupOf,
  saveSetup,
  withSlots,
  type LeagueSetup,
  type Lineup,
  type Scoring,
} from "./league-setup";

const USER_KEY = "ontheclock.keepers.sleeperUser.v1";

export type BarFetch = (
  url: string,
  init: {
    headers: Record<string, string>;
    signal?: AbortSignal;
    credentials?: "same-origin";
    method?: "GET";
  },
) => Promise<{ status: number; json(): Promise<unknown> }>;

export interface LeagueBarProps {
  readonly setup: LeagueSetup;
  readonly onChange: (setup: LeagueSetup) => void;
  readonly storage: TextStore;
  readonly serverUrl: string;
  readonly token: string;
  readonly fetch: BarFetch;
  /** One line about a setting this page can't use ("This page has no 2-QB list."). */
  readonly note?: string;
}

function useSetup(props: LeagueBarProps): (patch: Partial<LeagueSetup>) => void {
  return (patch) => {
    // Any fill or edit says the settings are the person's (they were read or typed).
    const merged = cleanSetup({ ...props.setup, settingsRead: true, ...patch }, props.setup);
    saveSetup(props.storage, merged);
    // A league filled in is the League page's league too.
    if ("source" in patch) sendLeagueToLeaguePage(props.storage);
    props.onChange(merged);
  };
}

/** A number box that keeps what is typed: the value is taken over once what stands in the
 * box is a whole (or decimal) number in range, so typing "12" goes through "1" without
 * the page rounding it up on the way, and the box shows the saved value again on leaving. */
function NumberBox(props: {
  readonly label: string;
  readonly value: number;
  readonly min: number;
  readonly max: number;
  readonly step?: number;
  /** A box that may be left empty: empty is 0 ("not known"). */
  readonly blank?: boolean;
  readonly onValue: (value: number) => void;
}): JSX.Element {
  const shown = (value: number): string =>
    props.blank === true && value === 0 ? "" : String(value);
  const [text, setText] = useState(shown(props.value));
  // A league filled in (or any other change) shows in the box, unless it already says so.
  useEffect(() => {
    setText((typed) =>
      (typed.trim() === "" ? 0 : Number(typed)) === props.value ? typed : shown(props.value),
    );
  }, [props.value]);
  const decimal = props.step !== undefined && props.step < 1;
  return (
    <label>
      {props.label}
      <input
        type="number"
        inputMode={decimal ? "decimal" : "numeric"}
        min={props.min}
        max={props.max}
        step={props.step ?? 1}
        placeholder={props.blank === true ? "not known" : undefined}
        value={text}
        onInput={(e) => {
          const typed = e.currentTarget.value;
          setText(typed);
          if (props.blank === true && typed.trim() === "") {
            props.onValue(0);
            return;
          }
          const n = Number(typed);
          const fine = decimal || Number.isInteger(n);
          if (typed.trim() !== "" && Number.isFinite(n) && fine && n >= props.min && n <= props.max)
            props.onValue(n);
        }}
        onBlur={() => setText(shown(props.value))}
      />
    </label>
  );
}

type Setter = { readonly set: (p: Partial<LeagueSetup>) => void };

function Fields(props: LeagueBarProps & Setter) {
  return (
    <div class="ots-league-form">
      <SizeFields {...props} />
      <DraftFields {...props} />
    </div>
  );
}

function SizeFields(props: LeagueBarProps & Setter) {
  const { setup, set } = props;
  const lineup = lineupOf(setup.slots);
  return (
    <>
      <NumberBox
        label="Teams"
        value={setup.teams}
        min={MIN_TEAMS}
        max={MAX_TEAMS}
        onValue={(teams) => set({ teams })}
      />
      <label>
        Scoring
        <select
          value={setup.scoring}
          onChange={(e) => set({ scoring: e.currentTarget.value as Scoring, scoringChecked: true })}
        >
          <option value="ppr">PPR</option>
          <option value="half">Half PPR</option>
          <option value="std">Standard</option>
        </select>
      </label>
      <label>
        Quarterbacks
        <select
          value={lineup}
          onChange={(e) =>
            set({ slots: withSlots(setup.slots, { lineup: e.currentTarget.value as Lineup }) })
          }
        >
          <option value="1qb">1 QB</option>
          <option value="sf">Superflex</option>
          <option value="2qb">2 QB</option>
        </select>
      </label>
      <NumberBox
        label="Flex spots"
        value={flexOf(setup.slots)}
        min={0}
        max={3}
        onValue={(flex) => set({ slots: withSlots(setup.slots, { flex }) })}
      />
      <NumberBox
        label="Bench"
        value={benchOf(setup.slots)}
        min={0}
        max={30}
        onValue={(bench) => set({ slots: withSlots(setup.slots, { bench }) })}
      />
    </>
  );
}

function DraftFields(props: LeagueBarProps & Setter) {
  const { setup, set } = props;
  return (
    <>
      <NumberBox
        label="Your draft spot"
        blank
        value={setup.slot}
        min={1}
        max={setup.teams}
        onValue={(slot) => set({ slot })}
      />
      <label>
        Draft type
        <select
          value={setup.auction ? "auction" : "snake"}
          onChange={(e) => set({ auction: e.currentTarget.value === "auction" })}
        >
          <option value="snake">Snake</option>
          <option value="auction">Auction</option>
        </select>
      </label>
      <label>
        Passing TD
        <select
          value={String(setup.passTd)}
          onChange={(e) => set({ passTd: e.currentTarget.value === "6" ? 6 : 4 })}
        >
          <option value="4">4 points</option>
          <option value="6">6 points</option>
        </select>
      </label>
      <NumberBox
        label="TE premium"
        value={setup.tePremium}
        min={0}
        max={2}
        step={0.25}
        onValue={(tePremium) => set({ tePremium })}
      />
    </>
  );
}

const KEY_WORDS = "This server wants an access key: put it in on the Account page.";

function failureWords(
  failure: { kind: "needs-key"; wrongKey: boolean } | { kind: "problem"; message: string },
): string {
  return failure.kind === "needs-key" ? KEY_WORDS : failure.message;
}

/** What a fill or read says. When the server wants a key, Sign in with Google is offered
 * too (when the server has it on), as on the other pages. */
function Said(props: { readonly message: string }): JSX.Element | null {
  if (props.message === "") return null;
  return (
    <>
      <p class="ots-league-note" role="status">
        {props.message}
      </p>
      {props.message === KEY_WORDS ? <GoogleOffer /> : null}
    </>
  );
}

/** The sign-in link, once the server says Google is on (asked only when a key is wanted). */
function GoogleOffer(): JSX.Element | null {
  if (useAccountProbe()?.google !== true) return null;
  return (
    <a class="otd-google" style={{ padding: "0 16px" }} href={googleStartHref(currentPath())}>
      Sign in with Google
    </a>
  );
}

/** A league filled in from Sleeper: its link and your username. */
function savedUser(storage: LeagueBarProps["storage"]): string {
  try {
    return storage.getItem(USER_KEY) ?? "";
  } catch {
    return ""; // storage that is blocked: the box starts empty
  }
}

type SetupSetter = (patch: Partial<LeagueSetup>) => void;

const SLEEPER_FILLED =
  "Filled in from your Sleeper league. Sleeper doesn't say how many RB, WR and TE start or what a passing touchdown pays: check those (4 points and the usual 2 RB, 2 WR, 1 TE are used).";

/** Read a Sleeper league into the setup; the words to show afterwards. */
async function readSleeperInto(
  props: LeagueBarProps,
  set: SetupSetter,
  id: string,
  user: string,
  /** An automatic read only lands if this still holds when the answer arrives. */
  stillWanted: () => boolean = () => true,
): Promise<string> {
  const answer = await readLeague(
    props.fetch as KeepersFetch,
    props.serverUrl,
    props.token,
    id,
    user,
    0,
  );
  if (!stillWanted()) return "";
  if (answer.kind !== "ok") return failureWords(answer);
  try {
    props.storage.setItem(USER_KEY, user.trim());
  } catch {
    // The username is only a convenience.
  }
  set(setupFromSleeper(answer.value.league, id));
  return `${sizeNote(answer.value.league.teams)}${SLEEPER_FILLED}`;
}

const USERNAME = /^[A-Za-z0-9_]{1,40}$/;

function SleeperFill(props: LeagueBarProps & Setter) {
  const { storage, set } = props;
  const [link, setLink] = useState(
    props.setup.source.kind === "sleeper" ? props.setup.source.id : "",
  );
  const [user, setUser] = useState(() => savedUser(storage));
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const fill = async (): Promise<void> => {
    const id = leagueIdFrom(link);
    if (id === null) {
      setMessage("That isn't a Sleeper league link or number.");
      return;
    }
    if (!USERNAME.test(user.trim())) {
      setMessage("Type your Sleeper username.");
      return;
    }
    setBusy(true);
    setMessage("");
    setMessage(await readSleeperInto(props, set, id, user));
    setBusy(false);
  };
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        void fill();
      }}
    >
      <label>
        Sleeper league link
        <input value={link} onInput={(e) => setLink(e.currentTarget.value)} autoComplete="off" />
      </label>
      <label>
        Your Sleeper username
        <input value={user} onInput={(e) => setUser(e.currentTarget.value)} autoComplete="off" />
      </label>
      <button type="submit" class="ot-btn" disabled={busy}>
        {busy ? "Reading…" : "Fill in from Sleeper"}
      </button>
      <Said message={message} />
    </form>
  );
}

/** Fill in an ESPN league the extension read; the words to show (a size it can't take). */
function applyEspn(set: SetupSetter, setup: LeagueSetup, league: EspnLeagueKept): string {
  set({
    source: { kind: "espn", id: league.leagueId },
    platform: "espn",
    teams: league.teams === null ? setup.teams : fitTeams(league.teams),
    // ESPN's scoring isn't in what the extension reads: never guessed silently.
    scoringChecked: false,
    ...(Object.keys(league.slots).length > 0 ? { slots: league.slots } : {}),
  });
  return league.teams === null ? "" : sizeNote(league.teams);
}

/** The Sleeper username for a league: the one the League page chose it with, else the one
 * typed last. */
function knownUser(storage: LeagueBarProps["storage"], leagueId: string): string {
  const choice = loadChoice(storage);
  if (choice !== null && choice.leagueId === leagueId) return choice.username;
  return savedUser(storage).trim();
}

/** A league named without its settings (chosen on the League page): say so, and fill them
 * in from that league in one press. */
function UnreadNote(props: LeagueBarProps & Setter & { readonly onForm: () => void }) {
  const { setup, set } = props;
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const fill = async (auto = false): Promise<void> => {
    const { source } = setup;
    if (source.kind === "typed") return;
    setBusy(true);
    if (source.kind === "sleeper") {
      const user = knownUser(props.storage, source.id);
      // Read by itself, the answer is used only if the saved setup still names this league
      // with its settings unread (nothing was typed or picked meanwhile).
      const same = (): boolean => {
        const now = loadSetup(props.storage);
        return now.source.kind === "sleeper" && now.source.id === source.id && !now.settingsRead;
      };
      if (USERNAME.test(user)) {
        setMessage(await readSleeperInto(props, set, source.id, user, auto ? same : undefined));
      } else {
        setMessage('Type your Sleeper username below and press "Fill in from Sleeper".');
        props.onForm();
      }
    } else {
      const got = await loadEspnLeagues(props.fetch as LeagueFetch, props.serverUrl, props.token);
      const league = got.kind === "ok" ? got.leagues.find((l) => l.leagueId === source.id) : null;
      if (league === null || league === undefined) {
        setMessage("The extension hasn't read this league yet: set the numbers below.");
        props.onForm();
      } else {
        setMessage(applyEspn(set, setup, league));
      }
    }
    setBusy(false);
  };
  const { source } = setup;
  const named = source.kind === "sleeper" && !setup.settingsRead ? source.id : null;
  // A league named on the League page is read by itself once, when the name is known.
  useEffect(() => {
    if (named !== null && USERNAME.test(knownUser(props.storage, named))) void fill(true);
  }, [named]);
  if (setup.settingsRead && message === "") return null;
  return (
    <div class="ots-league-fill">
      {setup.settingsRead ? null : (
        <>
          <p class="ots-league-note">
            This league's settings were not read: the numbers above are only a starting guess.
          </p>
          <button type="button" class="ot-btn" disabled={busy} onClick={() => void fill()}>
            {busy ? "Reading…" : "Fill in from this league"}
          </button>
        </>
      )}
      <Said message={message} />
    </div>
  );
}

function EspnFill(props: LeagueBarProps & { readonly set: (p: Partial<LeagueSetup>) => void }) {
  const [leagues, setLeagues] = useState<readonly EspnLeagueKept[]>([]);
  const [note, setNote] = useState("");
  useEffect(() => {
    let live = true;
    void loadEspnLeagues(props.fetch as LeagueFetch, props.serverUrl, props.token).then((got) => {
      if (!live) return;
      if (got.kind === "ok") {
        setLeagues(got.leagues);
        // A key put in since the refusal: its note (and the Google button) go.
        setNote((was) => (was === KEY_WORDS ? "" : was));
      } else if (got.kind === "needs-key") setNote(KEY_WORDS);
    });
    return () => {
      live = false;
    };
  }, [props.fetch, props.serverUrl, props.token]);
  const usable = leagues.filter((l) => l.teams !== null || Object.keys(l.slots).length > 0);
  if (usable.length === 0 && note === "") return null;
  return (
    <div class="ots-league-espn">
      {usable.map((league) => (
        <button
          type="button"
          class="ot-btn"
          key={league.leagueId}
          onClick={() => setNote(applyEspn(props.set, props.setup, league))}
        >
          Use ESPN league {league.leagueId}
          {league.teams === null ? "" : ` (${league.teams} teams)`}
        </button>
      ))}
      <Said message={note} />
    </div>
  );
}

export function LeagueBar(props: LeagueBarProps): JSX.Element {
  const [open, setOpen] = useState(false);
  const set = useSetup(props);
  const { setup } = props;
  const from =
    setup.source.kind === "typed"
      ? ""
      : setup.source.kind === "sleeper"
        ? ` · Sleeper league ${setup.source.id}`
        : ` · ESPN league ${setup.source.id}`;
  return (
    <section class="ots-league" aria-label="Your league">
      <div class="ots-league-line">
        <div>
          <strong>Your league</strong>
          <span>
            {describeSetup(setup)}
            {from}
          </span>
        </div>
        <button type="button" class="ot-btn" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Done" : "Change"}
        </button>
      </div>
      {setup.scoringChecked || open ? null : (
        <p class="ots-league-note">
          ESPN's scoring isn't read from your league. Open Change and check it.
        </p>
      )}
      {props.note === undefined ? null : <p class="ots-league-note">{props.note}</p>}
      <UnreadNote {...props} set={set} onForm={() => setOpen(true)} />
      {open ? (
        <>
          {setup.scoringChecked ? null : (
            <div class="ots-league-fill">
              <p class="ots-league-note" role="status">
                ESPN's scoring isn't read from your league. Choose it below, or confirm it.
              </p>
              <button type="button" class="ot-btn" onClick={() => set({ scoringChecked: true })}>
                {scoringWords(setup.scoring)} is right
              </button>
            </div>
          )}
          <Fields {...props} set={set} />
          <div class="ots-league-fill">
            <strong class="ots-league-note">Fill in from a league</strong>
            <EspnFill {...props} set={set} />
            <SleeperFill {...props} set={set} />
          </div>
        </>
      ) : null}
    </section>
  );
}
