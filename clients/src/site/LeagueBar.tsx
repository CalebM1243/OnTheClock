/**
 * "Your league": the one place the draft prep pages ask about your league. One row: the
 * league by name, its settings, what is left to do ("5 to do", which opens the list) and
 * Change, which opens the form in the page; the fields are named the same on every page. A
 * league can be filled in from Sleeper (its link and your username) or from an ESPN league the extension read; ESPN's scoring isn't read, so it stays "check this"
 * until the person has looked at it.
 */
import { NewSeasonLater } from "./NewSeasonLater";
import { AgainButton } from "./AgainButton";
import { passes, useAskAgain } from "./ask-again";
import { useAskedBesides, useFailureShown } from "./page-failed";
import { isFailure } from "./problem-words";
import type { RefObject, JSX } from "preact";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "preact/hooks";

import { LeagueSwitchLater } from "./LeagueSwitchLater";
import { Icon } from "./Icon";
import { RereadLater } from "./RereadLater";
import type { TextStore } from "../dashboard/remembered";
import { readLeague, type KeepersFetch } from "../keepers/ask";
import { GoogleButton } from "../ui/GoogleButton";
import { IDP_NOTICE } from "../core/idp";
import { currentPath, googleStartHref, useAccountProbe } from "./account-probe";
import { loadSetupWithLeague, sendLeagueToLeaguePage } from "./league-link";
import { loadChoice, loadYahooSetup, type LeagueFetch } from "../league/load";
import { platformLink } from "../league/platform-link";
import { useLeagueForm } from "./league-form-later";
import { useComeBack } from "./come-back";
import { BOARD_READY_HASH, READY_HREF } from "./links-to";
import { namedLeague } from "./named-league";
import { useDraftReadings } from "./draft-reading";
import { leagueSays, leftOf, readyFor, ReadyItems, ReadyLink, ReadyTag } from "./GetReady";
import { rememberRead } from "./last-read";
import { OPENS_IN_SUMMER, waitsForSummer } from "./summer-wait";
import { leagueKey, loadReady, rememberFacts, setupItems, type Fix, type Item } from "./ready";
import {
  syncWithEspn,
  loadKnownEspn,
  rememberSeen,
  setupFromKnown,
  wordsAfterFill,
  type EspnKnown,
} from "./espn-known";
import {
  setupFromSleeper,
  setupFromYahoo,
  yahooFillNote,
  sleeperFillNote,
  sleeperFormat,
  sizeNote,
  cleanSetup,
  describeSetup,
  describeShort,
  hasSavedLeague,
  saveSetup,
  type LeagueSetup,
} from "./league-setup";

const USER_KEY = "ontheclock.keepers.sleeperUser.v1";

export type BarFetch = LeagueFetch;

export interface LeagueBarProps {
  readonly setup: LeagueSetup;
  readonly onChange: (setup: LeagueSetup) => void;
  readonly storage: TextStore;
  readonly serverUrl: string;
  readonly token: string;
  readonly fetch: BarFetch;
  /** One line about this visit's settings, after a link that brought its own. */
  readonly note?: string;
  /** Counted up by the page to open Change at "Fill in from a league". */
  readonly choose?: number;
  /** Counted up by the page to open Change at the draft spot. */
  readonly needSpot?: number;
  /** Told once a league whose settings weren't here has been read, or can't be: a page
   * that draws from them waits for this (#1642). */
  readonly onSettled?: () => void;
  /** A page beside League: the league as one chip that opens the same settings. */
  readonly chip?: boolean;
  /** Practice and Scouting: an ESPN league whose newer read has run out can be chosen too, as
   * its last season ended. */
  readonly lastSeason?: boolean;
  /** One line without a card (its page's styles draw it), the other leagues behind Change. */
  readonly quiet?: boolean;
}

/** A new source, or a draft type picked by hand, is no longer known to be linear. */
const otherOrder = (patch: Partial<LeagueSetup>): Partial<LeagueSetup> =>
  "source" in patch || "auction" in patch ? { linear: false } : {};

/** What the parts of the bar share: change the setup, say one line about what just
 * happened, and look again at what is kept of the league's draft date. */
interface Shared {
  readonly set: (patch: Partial<LeagueSetup>) => void;
  readonly say: (words: string) => void;
  readonly onFacts: () => void;
}
export type PartProps = LeagueBarProps & Shared;

function useSetup(props: LeagueBarProps): (patch: Partial<LeagueSetup>) => void {
  return (patch) => {
    // Any fill or edit says the settings are the person's (they were read or typed).
    // An edit of the lineup or passing touchdown is the person's: it is not read again.
    const edited = "slots" in patch || "passTd" in patch ? { formatRead: true } : {};
    const merged = cleanSetup(
      { ...props.setup, settingsRead: true, ...edited, ...otherOrder(patch), ...patch },
      props.setup,
    );
    saveSetup(props.storage, merged);
    // A league filled in is the League page's league too.
    if ("source" in patch) sendLeagueToLeaguePage(props.storage);
    props.onChange(merged);
  };
}

export const KEY_WORDS = "Sign in to read your league.";

function failureWords(
  failure: { kind: "needs-key"; wrongKey: boolean } | { kind: "problem"; message: string },
): string {
  return failure.kind === "needs-key" ? KEY_WORDS : failure.message;
}

/** What a fill or read says. When the server wants a key, Sign in with Google is offered
 * too (when the server has it on), as on the other pages. */
export function Said(props: { readonly message: string }): JSX.Element | null {
  const probe = useAccountProbe();
  const onPractice = currentPath().startsWith("/app/practice/");
  // Practice's own Start button is its sign-in: one button to a page.
  const google = probe?.google === true && !onPractice;
  const atStart =
    props.message === KEY_WORDS && probe?.google === true && !probe.signedIn && onPractice;
  if (props.message === "") return null;
  const href = googleStartHref(currentPath());
  return (
    <>
      <p class="ots-league-note" role="status">
        {atStart ? "Press Sign in and start to read your league." : props.message}
      </p>
      {props.message === KEY_WORDS && google ? <GoogleButton href={href} /> : null}
    </>
  );
}

/** A league filled in from Sleeper: its link and your username. */
export function savedUser(storage: LeagueBarProps["storage"]): string {
  try {
    return storage.getItem(USER_KEY) ?? "";
  } catch {
    return ""; // storage that is blocked: the box starts empty
  }
}

type SetupSetter = (patch: Partial<LeagueSetup>) => void;

/** Read a Sleeper league into the setup; the words to show afterwards. */
export async function readSleeperInto(
  props: LeagueBarProps & Pick<Shared, "onFacts">,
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
  const league = answer.value.league;
  const patch = setupFromSleeper(league, id, answer.value.leagueName);
  set(patch);
  rememberRead(props.storage, patch, league.drafted);
  rememberFacts(props.storage, `sleeper:${id}`, {
    teams: league.leagueTeams ?? league.teams,
    dateMs: league.draftDate,
    readAt: Date.now(),
    drafted: league.drafted,
  });
  props.onFacts();
  return `${sizeNote(answer.value.league.leagueTeams ?? answer.value.league.teams)}${sleeperFillNote(answer.value.league)}`;
}

/** Read a Yahoo league into the setup; the words to show afterwards. */
export async function readYahooInto(
  props: LeagueBarProps & Pick<Shared, "onFacts">,
  set: SetupSetter,
  id: string,
  /** An automatic read only lands if this still holds when the answer arrives. */
  stillWanted: () => boolean = () => true,
): Promise<string> {
  const got = await loadYahooSetup(props.fetch, props.serverUrl, props.token, id);
  if (!stillWanted()) return "";
  if (got.kind !== "ok") return "message" in got ? got.message : KEY_WORDS;
  const league = got.setup.league;
  const patch = setupFromYahoo(got.setup, id);
  set(patch);
  rememberRead(props.storage, patch, league.drafted);
  rememberFacts(props.storage, `yahoo:${id}`, {
    teams: league.leagueTeams ?? league.teams,
    dateMs: league.draftDate,
    readAt: Date.now(),
    drafted: league.drafted,
  });
  props.onFacts();
  return `${sizeNote(league.leagueTeams ?? league.teams)}${yahooFillNote(got.setup)}`;
}

/** Yahoo asks for this line wherever its data shows. */
function FromYahoo({ id }: { readonly id: string }): JSX.Element {
  return (
    <p class="ots-league-note">
      <a
        href={platformLink("yahoo", id) ?? "https://football.fantasysports.yahoo.com/"}
        target="_blank"
        rel="noopener noreferrer"
      >
        Fantasy data provided by Yahoo Fantasy
      </a>
    </p>
  );
}

export const USERNAME = /^[A-Za-z0-9_]{1,40}$/;

/** A Sleeper league saved before its lineup and passing touchdown were read gets them
 * once, from the league (what the person already changed on the page stays). A failed
 * read changes nothing and is tried again next time. */
function SleeperRefresh(props: PartProps): null {
  const { setup, set, storage } = props;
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
      props.say(notes);
    });
    return () => {
      live = false;
    };
    // Once per page visit (the fill itself changes `setup`).
  }, [source.kind === "sleeper" ? source.id : "", setup.formatRead]);
  return null;
}

/** Fill in an ESPN league the extension read; the words to show (a size it can't take, a
 * draft spot ESPN hasn't set). */
export function applyEspn(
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

/** A league filled in by itself needs no words (the row names it), but for a size the pages
 * can't take. */
const quietWords = (league: EspnKnown): string =>
  league.teams === null ? "" : sizeNote(league.teams).trim();

const leagueName = (league: EspnKnown): string => league.name ?? `ESPN league ${league.leagueId}`;

/** The one ESPN league to start from on a first visit, or one to offer later. */
function onlyLeague(known: readonly EspnKnown[], setup: LeagueSetup): EspnKnown | undefined {
  return setup.source.kind === "typed" && known.length === 1 ? known[0] : undefined;
}

/** The person's only ESPN league, while the settings here were typed. */
interface Offer {
  readonly text: string;
  readonly use: () => void;
}

/** Keeps the league named here in step with ESPN on every page: the only ESPN league is
 * used on a first visit and offered otherwise, and a change ESPN made (draft spot, size,
 * scoring) is taken and said once. A failed read changes nothing. */
function useEspnWatch(props: PartProps): Offer | null {
  const { setup, set, storage } = props;
  const [known, setKnown] = useState<readonly EspnKnown[] | null>(null);
  useEffect(() => {
    let live = true;
    void loadKnownEspn(props.fetch, props.serverUrl, props.token).then((got) => {
      if (live) setKnown(got);
    });
    return () => {
      live = false;
    };
  }, [props.fetch, props.serverUrl, props.token]);
  useEffect(() => {
    if (known === null) return;
    // What follows fills in the ESPN league before the page draws again.
    const { kind } = setup.source;
    if (kind === "typed" || kind === "espn") props.onSettled?.();
    for (const l of known) {
      if (l.read) {
        rememberFacts(storage, `espn:${l.leagueId}`, {
          teams: l.teams ?? undefined,
          dateMs: l.draftDate,
          readAt: l.readAt,
          drafted: l.drafted,
        });
      }
    }
    props.onFacts();
    const only = onlyLeague(known, setup);
    // Asked when the read is in, not when the page opened: anything the person set meanwhile
    // is saved and stands.
    if (!hasSavedLeague(storage) && only !== undefined) {
      applyEspn(set, setup, storage, only);
      props.say(quietWords(only));
      return;
    }
    const id = setup.source.kind === "espn" ? setup.source.id : null;
    const mine = known.find((l) => l.leagueId === id);
    if (mine === undefined) return;
    if (!setup.settingsRead) {
      // Named on the League page with the last league's numbers: fill in the whole league.
      applyEspn(set, setup, storage, mine);
      props.say(quietWords(mine));
      return;
    }
    const { patch, lines } = syncWithEspn(storage, mine, setup);
    if (Object.keys(patch).length > 0) set(patch);
    rememberSeen(storage, mine);
    props.say(lines.join(" "));
    // Once per read: `set` and `setup` change with the fill itself.
  }, [known]);
  // A league switched to on the page (LeagueSwitch.tsx) with nothing kept is filled in too.
  const unread = setup.source.kind === "espn" && !setup.settingsRead ? setup.source.id : null;
  useEffect(() => {
    const mine = known?.find((l) => l.leagueId === unread);
    if (mine === undefined) return;
    applyEspn(set, setup, storage, mine);
    props.say(quietWords(mine));
  }, [unread]);
  const only = known === null ? undefined : onlyLeague(known, setup);
  if (only === undefined || !hasSavedLeague(storage)) return null;
  const size = only.teams === null ? "" : ` (${only.teams} teams)`;
  return {
    text: `Your ESPN league ${leagueName(only)}${size} isn't the one used here.`,
    use: () => props.say(usedWords(only, applyEspn(set, setup, storage, only))),
  };
}

/** The Sleeper username for a league: the one the League page chose it with, else the one
 * typed last. */
export function knownUser(storage: LeagueBarProps["storage"], leagueId: string): string {
  const choice = loadChoice(storage);
  if (choice !== null && choice.leagueId === leagueId) return choice.username;
  return savedUser(storage).trim();
}

/** A read that failed for a league named on the League page (`again` asks it once more;
 * `null`: there is none to ask): by itself once the connection is back, until when the page
 * works with guessed numbers, and with the page's own "Try again", which leaves the bar
 * quiet about this failure. */
function useReadAgain(went: string, again: (() => void) | null, say: (words: string) => void) {
  useAskAgain("the league's settings", again !== null && passes(went) ? again : undefined);
  useAskedBesides(
    again !== null && isFailure(went)
      ? () => {
          say("");
          again();
        }
      : undefined,
  );
}

/** A league named without its settings (chosen on the League page): they are read by
 * themselves when the name is known, else the open panel fills them in with one press. */
function UnreadFill(props: PartProps & { readonly open: boolean; readonly onForm: () => void }) {
  const { setup, set } = props;
  const [busy, setBusy] = useState(false);
  const [went, setWent] = useState("");
  const read = (words: string): void => {
    setWent(words);
    props.say(words);
  };
  const fill = async (auto = false): Promise<void> => {
    const { source } = setup;
    if (source.kind === "typed") return;
    setBusy(true);
    if (source.kind === "sleeper") {
      const user = knownUser(props.storage, source.id);
      // Read by itself, the answer is used only if the saved setup still names this league
      // with its settings unread (nothing was typed or picked meanwhile).
      const same = (): boolean => {
        // With the League page's league standing in, when the prep pages have none saved yet.
        const now = loadSetupWithLeague(props.storage);
        return now.source.kind === "sleeper" && now.source.id === source.id && !now.settingsRead;
      };
      if (USERNAME.test(user)) {
        const words = await readSleeperInto(props, set, source.id, user, auto ? same : undefined);
        read(words);
      } else {
        props.say('Type your Sleeper username below and press "Fill in from Sleeper".');
        props.onForm();
      }
    } else if (source.kind === "yahoo") {
      const same = (): boolean => {
        const now = loadSetupWithLeague(props.storage);
        return now.source.kind === "yahoo" && now.source.id === source.id && !now.settingsRead;
      };
      const words = await readYahooInto(props, set, source.id, auto ? same : undefined);
      read(words);
    } else {
      const got = await loadKnownEspn(props.fetch, props.serverUrl, props.token);
      const league = got.find((l) => l.leagueId === source.id);
      if (league === null || league === undefined) {
        props.say("The extension hasn't read this league yet: set the numbers below.");
        props.onForm();
      } else {
        props.say(applyEspn(set, setup, props.storage, league));
      }
    }
    setBusy(false);
  };
  const { source } = setup;
  const named =
    (source.kind === "sleeper" || source.kind === "yahoo") && !setup.settingsRead
      ? source.id
      : null;
  // A league named on the League page is read by itself once, when the name is known.
  useEffect(() => {
    if (named === null) return;
    // Yahoo knows who is asking, so it needs no name.
    if (source.kind === "yahoo" || USERNAME.test(knownUser(props.storage, named))) {
      void fill(true).finally(() => props.onSettled?.());
    } else props.onSettled?.();
  }, [named]);
  useReadAgain(went, named === null ? null : () => void fill(true), props.say);
  if (setup.settingsRead || !props.open) return null;
  return (
    <div class="ots-league-fill">
      <p class="ots-league-note">
        This league's settings were not read: the numbers here are only a starting guess.
      </p>
      <button
        type="button"
        class="ot-btn"
        data-field="fill"
        aria-disabled={busy}
        onClick={() => {
          if (!busy) void fill();
        }}
      >
        {busy ? "Reading…" : "Fill in from this league"}
      </button>
    </div>
  );
}

/** The settings, whole for a wide screen and screen readers, short for a phone. */
function Settings(props: {
  readonly setup: LeagueSetup;
  readonly waits: boolean;
}): JSX.Element | null {
  // Nothing to read before summer: the note under the row says so.
  if (props.waits && !props.setup.settingsRead) return null;
  const short = describeShort(props.setup);
  // A size nobody read is not shown (#2980).
  const whole = props.setup.settingsRead ? describeSetup(props.setup) : short;
  return (
    <>
      <span class="ots-league-set" data-short={short !== whole}>
        {whole}
      </span>
      {short === whole ? null : (
        <span class="ots-league-set ots-league-short" aria-hidden="true">
          {short}
        </span>
      )}
    </>
  );
}

/** What is left to do for the league here: the list's count before a draft, and otherwise
 * what the settings themselves lack. */
function useTodo(
  props: LeagueBarProps,
  { offer, looked }: { offer: Offer | null; looked: number },
) {
  const { setup, storage } = props;
  // A sheet printed or a practice finished on another page shows when the person is back.
  const back = useComeBack();
  const ready = useMemo(() => loadReady(storage), [storage, setup, looked, back]);
  // Asked only for a chosen league: a typed one has no list to put the answer in.
  const { fetch, serverUrl, token } = props;
  const chosen = setup.source.kind !== "typed";
  const league = leagueKey(setup.source) ?? undefined;
  const readings = useDraftReadings(fetch, serverUrl, token, chosen, league);
  const waits = waitsForSummer(setup, storage);
  const list = waits
    ? null
    : readyFor({ setup, ready, readings, ...leagueSays(storage, setup.source) });
  // After the draft (or for typed settings) only what the settings themselves lack is left.
  const items: readonly Item[] = waits
    ? []
    : (list?.items ?? setupItems(setup).filter((item) => item.mark === "todo"));
  return { waits, list, items, left: leftOf(items) + (offer === null ? 0 : 1) };
}

/** What opens under the tag when there is no list on the Draft page to lead to. */
function Todo(props: {
  readonly todo: ReturnType<typeof useTodo>;
  readonly offer: Offer | null;
  readonly open: boolean;
  readonly onFix: (at: Fix) => void;
}): JSX.Element {
  const { todo, offer } = props;
  return (
    <div class="ots-ready" hidden={!props.open}>
      {offer === null ? null : (
        <p class="ots-ready-offer">
          {offer.text}{" "}
          <button type="button" class="ots-ready-fix" onClick={offer.use}>
            Use my ESPN league
          </button>
        </p>
      )}
      <ReadyItems items={todo.items} onFix={props.onFix} />
    </div>
  );
}

/** The form behind Change, or why it isn't here. */
function Change(props: PartProps & { readonly form: ReturnType<typeof useLeagueForm> }) {
  const { form, ...part } = props;
  if (form.form !== null) return <form.form {...part} />;
  if (!form.lost) return null;
  return (
    <p class="ots-league-note" role="alert">
      The settings didn't load. Check your internet, then try again.{" "}
      <AgainButton what="league settings" onClick={form.again} />
    </p>
  );
}

type Open = "todo" | "form" | null;

/** The addresses the to-do list's links use. Its old one here sends on to the list on the
 * Draft page, or opens what is under the tag where that page has none; "#set-scoring" and the
 * like open the form at that field. */
function useListAddress(
  section: RefObject<HTMLElement | null>,
  { listed, show, fix }: { listed: boolean; show: () => void; fix: (at: Fix) => void },
): void {
  const [hash, setHash] = useState(() => location.hash);
  useEffect(() => {
    const look = (): void => setHash(location.hash);
    addEventListener("hashchange", look);
    return () => removeEventListener("hashchange", look);
  }, []);
  useEffect(() => {
    const at = /^#set-(fill|league|scoring|slot)$/.exec(hash)?.[1];
    if (at !== undefined) {
      fix(at as Fix);
      return;
    }
    if (hash !== BOARD_READY_HASH) return;
    // `listed` can turn true a moment later, when a first visit's league is read.
    if (listed) {
      location.replace(READY_HREF);
      return;
    }
    show();
    section.current?.scrollIntoView?.({ block: "start" });
  }, [hash, listed]);
}

/** What the page, and a league that starts defenders, has to say under the row, and where a
 * Yahoo league's data is from. */
function Notes(props: {
  readonly note: LeagueBarProps["note"];
  readonly defenders: number;
  readonly source: LeagueSetup["source"];
  readonly waits: boolean;
}): JSX.Element {
  return (
    <>
      {props.waits ? <p class="ots-league-note ots-league-waits">{OPENS_IN_SUMMER}</p> : null}
      {props.note === undefined ? null : <p class="ots-league-note">{props.note}</p>}
      {props.defenders > 0 ? (
        <p class="ots-league-note" role="note">
          {IDP_NOTICE}
        </p>
      ) : null}
      {props.source.kind === "yahoo" ? <FromYahoo id={props.source.id} /> : null}
    </>
  );
}

/** The league's name and settings, and what opens the form: a row with its button, or on a
 * page beside League the whole of it as one chip. */
function Line(
  props: LeagueBarProps & {
    readonly row: RefObject<HTMLButtonElement | null>;
    readonly open: boolean;
    readonly waits: boolean;
    readonly onOpen: () => void;
    readonly tag: JSX.Element | null;
  },
): JSX.Element {
  const { setup, chip, open } = props;
  const name =
    setup.source.kind === "typed" ? "Settings" : namedLeague(setup.source, props.storage);
  const words = open ? "Done" : "Change";
  const button = (
    <button
      ref={props.row}
      type="button"
      class={chip ? "ots-chip" : "ot-btn"}
      aria-expanded={open}
      onClick={props.onOpen}
    >
      {chip ? (
        <>
          <strong>{name}</strong>
          <Settings setup={setup} waits={props.waits} />
          <Icon name="chevron-down" />
          <span class="ot-sr">{words}</span>
        </>
      ) : (
        words
      )}
    </button>
  );
  return (
    <div class="ots-league-line">
      {chip ? null : (
        <div>
          <strong>{name}</strong>
          <Settings setup={setup} waits={props.waits} />
        </div>
      )}
      {chip ? button : props.tag}
      {chip ? props.tag : button}
    </div>
  );
}

export function LeagueBar(props: LeagueBarProps): JSX.Element {
  const { setup } = props;
  const [open, setOpen] = useState<Open>(null);
  const [aim, setAim] = useState<Fix | null>(null);
  const [said, setSaid] = useState("");
  const told = useFailureShown();
  const [looked, setLooked] = useState(0);
  const section = useRef<HTMLElement>(null);
  const part: PartProps = {
    ...props,
    set: useSetup(props),
    say: (words) => setSaid(words),
    onFacts: () => setLooked((n) => n + 1),
  };
  const offer = useEspnWatch(part);
  const todo = useTodo(props, { offer, looked });
  const form = useLeagueForm(open === "form");
  const toggle = (which: Open): void => setOpen(open === which ? null : which);
  const fix = (at: Fix): void => {
    setOpen("form");
    setAim(at);
  };
  // A league nothing was read of keeps its box here: this is where it gets read.
  const listed = todo.list?.checked === true;
  useListAddress(section, { listed, show: () => setOpen("todo"), fix });
  useAsked(props.choose, () => fix("league"));
  useAsked(props.needSpot, () => fix("slot"));
  useEffect(() => {
    if (aim === null || form.form === null) return;
    goToField(section.current, aim);
    setAim(null);
  }, [aim, form.form]);
  const tag = todo.left > 0 || listed;
  const { row, onFocusIn } = useKeptPlace();
  return (
    <section
      class={props.chip ? "ots-league ots-leaguechip" : "ots-league"}
      aria-label="Your league"
      ref={section}
      onFocusIn={onFocusIn}
    >
      <Line
        {...props}
        row={row}
        open={open === "form"}
        waits={todo.waits}
        onOpen={() => toggle("form")}
        tag={
          listed ? (
            <ReadyLink left={todo.left} />
          ) : tag ? (
            <ReadyTag left={todo.left} open={open === "todo"} onToggle={() => toggle("todo")} />
          ) : null
        }
      />
      {/* A page that keeps one row has the other leagues behind its chip or Change. */}
      {(props.chip || props.quiet) && open !== "form" ? null : <LeagueSwitchLater {...part} />}
      {/* The page's own block has said it already (#2980). */}
      <Said message={told && isFailure(said) ? "" : said} />
      <Notes
        {...{ note: props.note, source: setup.source, waits: todo.waits }}
        defenders={setup.defenders}
      />
      {tag && !listed ? (
        <Todo todo={todo} offer={offer} open={open === "todo"} onFix={fix} />
      ) : null}
      <UnreadFill {...part} open={open === "form"} onForm={() => fix("fill")} />
      <NewSeasonLater {...part} />
      <SleeperRefresh {...part} />
      <RereadLater {...part} />
      {open === "form" ? <Change {...part} form={form} /> : null}
    </section>
  );
}

/** Some buttons in the row leave once they have done their work ("Use my ESPN league", "PPR
 * is right"): a keyboard standing on one goes to the row's own button, not to nowhere. */
function useKeptPlace() {
  const row = useRef<HTMLButtonElement>(null);
  const stood = useRef<EventTarget | null>(null);
  useLayoutEffect(() => {
    if (!(stood.current instanceof HTMLElement) || stood.current.isConnected) return;
    stood.current = null;
    if (document.activeElement === document.body) row.current?.focus({ preventScroll: true });
  });
  const onFocusIn = (event: FocusEvent): void => {
    stood.current = event.target;
  };
  return { row, onFocusIn };
}

/** Runs `open` each time the page counts one of its asks up. */
function useAsked(count: number | undefined, open: () => void): void {
  useEffect(() => {
    if ((count ?? 0) > 0) open();
  }, [count]);
}

/** Puts the reader at the field the to-do list named. */
function goToField(section: HTMLElement | null, at: Fix): void {
  const field = section?.querySelector<HTMLElement>(`[data-field~="${at}"]`);
  if (field === null || field === undefined) return;
  const control = field.matches("button")
    ? field
    : field.querySelector<HTMLElement>("input, select, button");
  control?.focus({ preventScroll: true });
  field.scrollIntoView?.({ block: "center" });
}
