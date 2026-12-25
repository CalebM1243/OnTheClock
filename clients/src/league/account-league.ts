/**
 * The league kept with the signed-in account (issue #1319), so a second device knows it.
 * A choice made on a device always wins there: the account's is read only where nothing
 * is saved, or written when it has none yet or the person picks here. Signed in with
 * Google only; with an access key nothing is sent. Both calls give up quietly.
 */
import { useEffect, useRef, useState } from "preact/hooks";

import { probeAccount } from "../site/account-probe";
import { rememberEspn, rememberPlatform, rememberSleeper } from "../site/league-link";
import { carried, linkText } from "./iphone-carry";
import { ESPN_CHOICE_KEY, loadChoice, loadPlatform, type LeagueFetch } from "./load";
import type { TextStore } from "../dashboard/remembered";

export const ACCOUNT_LEAGUE = "/api/v1/account/league";
/** The longest the page waits before it asks for the league itself. */
export const WAIT_MS = 2000;

export interface SavedLeague {
  readonly platform: "sleeper" | "espn";
  readonly leagueId: string;
  readonly username: string | null;
}

/** The league this device has chosen, or `null`. */
export function deviceLeague(store: TextStore): SavedLeague | null {
  if (loadPlatform(store) === "espn") {
    const id = store.getItem(ESPN_CHOICE_KEY) ?? "";
    return id === "" ? null : { platform: "espn", leagueId: id, username: null };
  }
  const choice = loadChoice(store);
  return choice === null
    ? null
    : { platform: "sleeper", leagueId: choice.leagueId, username: choice.username };
}

/** Anything saved at all, on either platform. */
function hasLeague(store: TextStore): boolean {
  return loadChoice(store) !== null || (store.getItem(ESPN_CHOICE_KEY) ?? "") !== "";
}

/** The server's answer as a league this page accepts, `null` for none or nonsense. */
function parsed(body: unknown): SavedLeague | null {
  if (typeof body !== "object" || body === null) return null;
  const { platform, leagueId, username } = body as Record<string, unknown>;
  if ((platform !== "sleeper" && platform !== "espn") || typeof leagueId !== "string") return null;
  const name = typeof username === "string" ? username : null;
  const text = linkText(platform, leagueId, name);
  return text === null || carried(text) === null
    ? null
    : { platform, leagueId, username: platform === "sleeper" ? name : null };
}

/** `undefined`: it couldn't be read (so nothing is to be written over it). */
export async function readAccountLeague(
  fetchFn: LeagueFetch,
  serverUrl: string,
): Promise<SavedLeague | null | undefined> {
  try {
    const answer = await fetchFn(`${serverUrl}${ACCOUNT_LEAGUE}`, { headers: {} });
    return answer.status === 200 ? parsed(await answer.json()) : undefined;
  } catch {
    return undefined;
  }
}

export async function sendAccountLeague(
  fetchFn: LeagueFetch,
  serverUrl: string,
  league: SavedLeague,
): Promise<void> {
  try {
    await fetchFn(`${serverUrl}${ACCOUNT_LEAGUE}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(league),
    });
  } catch {
    // Not sent: this device keeps its league, and the next pick sends again.
  }
}

/** Take the account's league as if it had been picked on this device. */
function pickHere(store: TextStore, league: SavedLeague): void {
  try {
    if (league.platform === "espn") rememberEspn(store, league.leagueId);
    else if (league.username !== null) {
      rememberSleeper(store, { leagueId: league.leagueId, username: league.username });
    }
    rememberPlatform(store, league.platform);
  } catch {
    // Blocked or full storage: the chooser asks, as it would anyway.
  }
}

export interface AccountLeague {
  /** Asking the account: don't show "Choose your league" yet. */
  readonly waiting: boolean;
  /** Call after the person taps a league or a site on this page, never after the page chose
   * by itself. */
  readonly picked: () => void;
}

export function useAccountLeague(
  props: { readonly storage: TextStore; readonly fetch: LeagueFetch; readonly serverUrl: string },
  token: string,
  taken: () => void,
): AccountLeague {
  const { storage, fetch, serverUrl } = props;
  // Only once the server says "signed in": everyone else is asked for a league at once.
  const [waiting, setWaiting] = useState(false);
  /** Picked here while the account's answer was on its way: it must not be replaced. */
  const chose = useRef(false);
  const signedIn = async (): Promise<boolean> =>
    token === "" && (await probeAccount())?.signedIn === true;
  useEffect(() => {
    let live = true;
    let late = false;
    const timer = setTimeout(() => {
      late = true; // the chooser is showing: it stays, whatever arrives
      setWaiting(false);
    }, WAIT_MS);
    const run = async (): Promise<void> => {
      if (!(await signedIn()) || !live || late) return;
      setWaiting(!hasLeague(storage));
      const theirs = await readAccountLeague(fetch, serverUrl);
      if (!live || theirs === undefined) return;
      const mine = deviceLeague(storage);
      if (theirs === null) {
        if (mine !== null) await sendAccountLeague(fetch, serverUrl, mine);
      } else if (!late && !chose.current && !hasLeague(storage)) {
        pickHere(storage, theirs);
        taken();
      }
    };
    void run().finally(() => {
      clearTimeout(timer);
      if (live) setWaiting(false);
    });
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [token, fetch, serverUrl, storage]);
  const picked = (): void => {
    const mine = deviceLeague(storage);
    if (mine === null) return; // a site with no league chosen there is no pick
    chose.current = true;
    void signedIn().then((yes) => {
      if (yes) void sendAccountLeague(fetch, serverUrl, mine);
    });
  };
  return { waiting, picked };
}
