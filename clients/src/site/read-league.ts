/**
 * Reading a league into "Your league": what the league bar does on a prep page, in a file of
 * its own so that the Draft page, which has no bar, can do it too (#3328).
 */
import type { TextStore } from "../dashboard/remembered";
import { readLeague, type Failure, type KeepersFetch } from "../keepers/ask";
import { loadChoice, type LeagueFetch } from "../league/load";
import { rememberRead } from "./last-read";
import { loadSetupWithLeague, sendLeagueToLeaguePage } from "./league-link";
import {
  cleanSetup,
  saveSetup,
  setupFromSleeper,
  sizeNote,
  sleeperFillNote,
  type LeagueSetup,
} from "./league-setup";
import { loadKnownEspn, rememberSeen, setupFromKnown, wordsAfterFill } from "./espn-known";
import type { EspnKnown } from "./espn-known";
import { rememberFacts } from "./ready";

const USER_KEY = "ontheclock.keepers.sleeperUser.v1";

export const USERNAME = /^[A-Za-z0-9_]{1,40}$/;
export const KEY_WORDS = "Sign in to read your league.";

/** A league filled in from Sleeper: its link and your username. */
export function savedUser(storage: TextStore): string {
  try {
    return storage.getItem(USER_KEY) ?? "";
  } catch {
    return ""; // storage that is blocked: the box starts empty
  }
}

/** The Sleeper username for a league: the one the League page chose it with, else the one
 * typed last. */
export function knownUser(storage: TextStore, leagueId: string): string {
  const choice = loadChoice(storage);
  if (choice !== null && choice.leagueId === leagueId) return choice.username;
  return savedUser(storage).trim();
}

type SetupSetter = (patch: Partial<LeagueSetup>) => void;

interface Reader {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly storage: TextStore;
  readonly onFacts: () => void;
}

function failureWords(failure: Failure): string {
  return failure.kind === "needs-key" ? KEY_WORDS : failure.message;
}

/** Read a Sleeper league into the setup; the words to show afterwards. */
export async function readSleeperInto(
  props: Reader,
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

/** The league `key` (`sleeper:123`) if it is the one in use and its settings are unread. */
function unread(storage: TextStore, key: string): LeagueSetup | null {
  const setup = loadSetupWithLeague(storage);
  const { source } = setup;
  if (source.kind === "typed" || setup.settingsRead) return null;
  return `${source.kind}:${source.id}` === key ? setup : null;
}

/** Read `key`'s settings into "Your league" without a bar, as the bar would. A failed read,
 * or an unknown Sleeper username, changes nothing. */
async function read(storage: TextStore, key: string, token: string): Promise<void> {
  const [kind, id = ""] = key.split(":");
  if (unread(storage, key) === null) return;
  const props: Reader = {
    fetch: (url, init) => fetch(url, init),
    serverUrl: location.origin,
    token,
    storage,
    onFacts: () => undefined,
  };
  // Only while the saved setup still names this league unread: something typed meanwhile wins.
  const set = (patch: Partial<LeagueSetup>): void => {
    const setup = unread(storage, key);
    if (setup === null) return;
    saveSetup(
      storage,
      cleanSetup({ ...setup, settingsRead: true, linear: false, ...patch }, setup),
    );
    sendLeagueToLeaguePage(storage);
  };
  if (kind === "sleeper") {
    const user = knownUser(storage, id);
    if (!USERNAME.test(user)) return;
    await readSleeperInto(props, set, id, user, () => unread(storage, key) !== null);
  } else if (kind === "espn") {
    const known = await loadKnownEspn(props.fetch, props.serverUrl, token);
    const league = known.find((l) => l.leagueId === id);
    const setup = unread(storage, key);
    if (league !== undefined && setup !== null) applyEspn(set, setup, storage, league);
  }
}

const asked = new WeakMap<TextStore, Map<string, Promise<void>>>();

/** As `read`, once for a visit: a second part asking meanwhile waits for the same answer. */
export function readOnce(storage: TextStore, key: string, token: string): Promise<void> {
  const mine = asked.get(storage) ?? new Map<string, Promise<void>>();
  asked.set(storage, mine);
  const found = mine.get(key) ?? read(storage, key, token).catch(() => undefined);
  mine.set(key, found);
  return found;
}
