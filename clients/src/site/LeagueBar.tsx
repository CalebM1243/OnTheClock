/**
 * "Your league": the one place the draft prep pages ask about your league. A line of plain
 * words and Change, which opens the form in the page; the fields are named the same on
 * every page. A league can be filled in from Sleeper (its link and your username) or from
 * an ESPN league the extension read; ESPN's scoring isn't read, so it stays "check this"
 * until the person has looked at it.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { leagueIdFrom, readLeague, type KeepersFetch } from "../keepers/load";
import { BrowserFirst } from "../ui/BrowserFirst";
import { currentPath, googleStartHref, useAccountProbe } from "./account-probe";
import { sendLeagueToLeaguePage } from "./league-link";
import { loadChoice, type LeagueFetch } from "../league/load";
import { namedLeague } from "./named-league";
import { rememberFacts } from "./ready";
import {
  syncWithEspn,
  loadKnownEspn,
  loadKnownRead,
  rememberSeen,
  setupFromKnown,
  wordsAfterFill,
  type EspnKnown,
} from "./espn-known";
import {
  MAX_TEAMS,
  setupFromSleeper,
  sleeperFillNote,
  sleeperFormat,
  sizeNote,
  MIN_TEAMS,
  benchOf,
  cleanSetup,
  loadSetup,
  describeSetup,
  hasSavedLeague,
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
  /** Told after the bar kept what a read said of a league's draft date (the Get ready list
   * on the Board looks again). The bar keeps it itself, so every prep page does. */
  readonly onFacts?: () => void;
}

function useSetup(props: LeagueBarProps): (patch: Partial<LeagueSetup>) => void {
  return (patch) => {
    // Any fill or edit says the settings are the person's (they were read or typed).
    // An edit of the lineup or passing touchdown is the person's: it is not read again.
    const edited = "slots" in patch || "passTd" in patch ? { formatRead: true } : {};
    const merged = cleanSetup(
      { ...props.setup, settingsRead: true, ...edited, ...patch },
      props.setup,
    );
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

const KEY_WORDS = "Sign in to read your league.";

function failureWords(
  failure: { kind: "needs-key"; wrongKey: boolean } | { kind: "problem"; message: string },
): string {
  return failure.kind === "needs-key" ? KEY_WORDS : failure.message;
}

/** What a fill or read says. When the server wants a key, Sign in with Google is offered
 * too (when the server has it on), as on the other pages. */
export function Said(props: { readonly message: string }): JSX.Element | null {
  const probe = useAccountProbe();
  // Practice has no sign-in button until its Start button is pressed: name that one.
  const atStart =
    props.message === KEY_WORDS &&
    probe?.google === true &&
    !probe.signedIn &&
    currentPath().startsWith("/app/practice/");
  if (props.message === "") return null;
  return (
    <>
      <p class="ots-league-note" role="status">
        {atStart ? "Press Sign in and start to read your league." : props.message}
      </p>
      {props.message === KEY_WORDS ? <GoogleOffer /> : null}
    </>
  );
}

/** The sign-in link, once the server says Google is on (asked only when a key is wanted). */
function GoogleOffer(): JSX.Element | null {
  const google = useAccountProbe()?.google === true;
  // Practice's own key form has the button: one button to a page.
  if (!google || currentPath().startsWith("/app/practice/")) return null;
  const href = googleStartHref(currentPath());
  return (
    <BrowserFirst href={href}>
      <a class="otd-google" style={{ padding: "0 16px" }} href={href}>
        Sign in with Google
      </a>
    </BrowserFirst>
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
  const league = answer.value.league;
  rememberFacts(props.storage, `sleeper:${id}`, {
    dateMs: league.draftDate,
    readAt: Date.now(),
    drafted: league.drafted,
  });
  props.onFacts?.();
  return `${sizeNote(answer.value.league.teams)}${sleeperFillNote(answer.value.league)}`;
}

const USERNAME = /^[A-Za-z0-9_]{1,40}$/;

/** A Sleeper league saved before its lineup and passing touchdown were read gets them
 * once, from the league (what the person already changed on the page stays). A failed
 * read changes nothing and is tried again next time. */
function SleeperRefresh(props: LeagueBarProps & Setter) {
  const { setup, set, storage } = props;
  const [said, setSaid] = useState("");
  const { source } = setup;
  // What the read answers into is the newest setup and `set`, not the ones it started with.
  const latest = useRef({ setup, set });
  latest.current = { setup, set };
  useEffect(() => {
    const user = savedUser(storage).trim();
    if (source.kind !== "sleeper" || !setup.settingsRead || setup.formatRead) return;
    if (!USERNAME.test(user)) return;
    let live = true;
    void readLeague(
      props.fetch as KeepersFetch,
      props.serverUrl,
      props.token,
      source.id,
      user,
      0,
    ).then((answer) => {
      if (!live || answer.kind !== "ok") return;
      const now = latest.current;
      // Edited while the read ran: it is the person's now.
      if (now.setup.formatRead) return;
      now.set(sleeperFormat(answer.value.league));
      const notes = sleeperFillNote(answer.value.league).replace(
        "Filled in from your Sleeper league.",
        "Your Sleeper league's lineup and passing touchdown were read.",
      );
      setSaid(notes);
    });
    return () => {
      live = false;
    };
    // Once per page visit (the fill itself changes `setup`).
  }, [source.kind === "sleeper" ? source.id : "", setup.formatRead]);
  return said === "" ? null : (
    <p class="ots-league-note" role="status">
      {said}
    </p>
  );
}

function SleeperFill(
  props: LeagueBarProps & Setter & { readonly onKeyNote: (on: boolean) => void },
) {
  const { storage, set } = props;
  const [link, setLink] = useState(
    props.setup.source.kind === "sleeper" ? props.setup.source.id : "",
  );
  const [user, setUser] = useState(() => savedUser(storage));
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const { onKeyNote } = props;
  // The key note shows once on the bar: here while this form says it, else with the ESPN list.
  useEffect(() => onKeyNote(message === KEY_WORDS), [message]);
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

/** Fill in an ESPN league the extension read; the words to show (a size it can't take, a
 * draft spot ESPN hasn't set). */
function applyEspn(
  set: SetupSetter,
  setup: LeagueSetup,
  storage: TextStore,
  league: EspnKnown,
): string {
  set(setupFromKnown(league, setup));
  rememberSeen(storage, league);
  return wordsAfterFill(league);
}

/** "Using your ESPN league X." and what filling it in had to say. */
const usedWords = (league: EspnKnown, note: string): string =>
  `Using your ESPN league ${league.name ?? league.leagueId}. ${note}`.trim();

const leagueName = (league: EspnKnown): string => league.name ?? `ESPN league ${league.leagueId}`;

/** The one ESPN league to start from on a first visit, or one to offer later. */
function onlyLeague(known: readonly EspnKnown[], setup: LeagueSetup): EspnKnown | undefined {
  return setup.source.kind === "typed" && known.length === 1 ? known[0] : undefined;
}

/** Keeps the league named here in step with ESPN on every page: the only ESPN league is
 * used on a first visit and offered otherwise, and a change ESPN made (draft spot, size,
 * scoring) is taken and said once. A failed read changes nothing. */
function EspnWatch(props: LeagueBarProps & Setter) {
  const { setup, set, storage } = props;
  const [known, setKnown] = useState<readonly EspnKnown[] | null>(null);
  const [said, setSaid] = useState("");
  useEffect(() => {
    let live = true;
    void loadKnownEspn(props.fetch as LeagueFetch, props.serverUrl, props.token).then((got) => {
      if (live) setKnown(got);
    });
    return () => {
      live = false;
    };
  }, [props.fetch, props.serverUrl, props.token]);
  useEffect(() => {
    if (known === null) return;
    for (const l of known) {
      if (l.read) {
        rememberFacts(storage, `espn:${l.leagueId}`, {
          dateMs: l.draftDate,
          readAt: l.readAt,
          drafted: l.drafted,
        });
      }
    }
    props.onFacts?.();
    const only = onlyLeague(known, setup);
    // Asked when the read is in, not when the page opened: anything the person set meanwhile
    // is saved and stands.
    if (!hasSavedLeague(storage) && only !== undefined) {
      setSaid(usedWords(only, applyEspn(set, setup, storage, only)));
      return;
    }
    const id = setup.source.kind === "espn" ? setup.source.id : null;
    const mine = known.find((l) => l.leagueId === id);
    if (mine === undefined) return;
    if (!setup.settingsRead) {
      // Named on the League page with the last league's numbers: fill in the whole league.
      setSaid(usedWords(mine, applyEspn(set, setup, storage, mine)));
      return;
    }
    const { patch, lines } = syncWithEspn(storage, mine, setup);
    if (Object.keys(patch).length > 0) set(patch);
    rememberSeen(storage, mine);
    setSaid(lines.join(" "));
    // Once per read: `set` and `setup` change with the fill itself.
  }, [known]);
  const only = known === null ? undefined : onlyLeague(known, setup);
  return (
    <>
      {said === "" ? null : (
        <p class="ots-league-note" role="status">
          {said}
        </p>
      )}
      {only === undefined || !hasSavedLeague(storage) ? null : (
        <div class="ots-league-fill">
          <p class="ots-league-note">
            Your ESPN league {leagueName(only)}
            {only.teams === null ? "" : ` (${only.teams} teams)`} isn't the one used here.
          </p>
          <button
            type="button"
            class="ot-btn"
            onClick={() => setSaid(usedWords(only, applyEspn(set, setup, storage, only)))}
          >
            Use my ESPN league
          </button>
        </div>
      )}
    </>
  );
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
      const got = await loadKnownEspn(props.fetch as LeagueFetch, props.serverUrl, props.token);
      const league = got.find((l) => l.leagueId === source.id);
      if (league === null || league === undefined) {
        setMessage("The extension hasn't read this league yet: set the numbers below.");
        props.onForm();
      } else {
        setMessage(applyEspn(set, setup, props.storage, league));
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

function EspnFill(
  props: LeagueBarProps & {
    readonly set: (p: Partial<LeagueSetup>) => void;
    readonly quietKey: boolean;
  },
) {
  const [leagues, setLeagues] = useState<readonly EspnKnown[]>([]);
  const [note, setNote] = useState("");
  useEffect(() => {
    let live = true;
    void loadKnownRead(props.fetch as LeagueFetch, props.serverUrl, props.token).then((got) => {
      if (!live) return;
      setLeagues(got.leagues);
      // A key put in since the refusal: its note (and the Google button) go.
      setNote(got.needsKey ? KEY_WORDS : (was) => (was === KEY_WORDS ? "" : was));
    });
    return () => {
      live = false;
    };
  }, [props.fetch, props.serverUrl, props.token]);
  const usable = leagues.filter((l) => l.teams !== null || Object.keys(l.slots).length > 0);
  const said = props.quietKey && note === KEY_WORDS ? "" : note;
  if (usable.length === 0 && said === "") return null;
  return (
    <div class="ots-league-espn">
      {usable.map((league) => (
        <button
          type="button"
          class="ot-btn"
          key={league.leagueId}
          onClick={() => setNote(applyEspn(props.set, props.setup, props.storage, league))}
        >
          Use ESPN league {league.name ?? league.leagueId}
          {league.teams === null ? "" : ` (${league.teams} teams)`}
        </button>
      ))}
      <Said message={said} />
    </div>
  );
}

export function LeagueBar(props: LeagueBarProps): JSX.Element {
  const [open, setOpen] = useState(false);
  const [sleeperKeyNote, setSleeperKeyNote] = useState(false);
  const set = useSetup(props);
  const { setup } = props;
  const from =
    setup.source.kind === "typed" ? "" : ` · ${namedLeague(setup.source, props.storage)}`;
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
      <EspnWatch {...props} set={set} />
      <SleeperRefresh {...props} set={set} />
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
            <EspnFill {...props} set={set} quietKey={sleeperKeyNote} />
            <SleeperFill {...props} set={set} onKeyNote={setSleeperKeyNote} />
          </div>
        </>
      ) : null}
    </section>
  );
}
