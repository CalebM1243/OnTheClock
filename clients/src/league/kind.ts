/** How the league on screen is played (guillotine, best ball or as usual), for the More list,
 * the Lineup tab and the pages that need head-to-head games (issues #1465, #1568). The last
 * answer is kept on the device, so the menu opens with the rows it had and does not jump. */
import { useEffect, useState } from "preact/hooks";

import { chosenLeague, ESPN_CHOICE_KEY, loadEspnLeagues, loadSleeperKind } from "./load";
import { SOME_MOVES, type NoMoves, type Play } from "./play";
import { isDynasty, rememberKind as rememberKeeps } from "../site/league-kind";
import type { TabProps } from "./types";

export const KIND_KEY = "ontheclock.league.guillotine.v1";

/** Kept as `true` (guillotine) and `false` before best ball leagues were told apart. */
type Kinds = Record<string, boolean | "best" | "settled">;
/** Reading what is kept needs no more than this. */
type Kept = Pick<TabProps["storage"], "getItem">;

const asPlay = (kept: Kinds[string] | undefined): Play | null => {
  if (kept === undefined) return null;
  if (typeof kept === "string") return kept;
  return kept ? "guillotine" : "usual";
};
const asKept = (play: Play): Kinds[string] =>
  play === "best" || play === "settled" ? play : play === "guillotine";

function kinds(storage: Kept): Kinds {
  try {
    const kept: unknown = JSON.parse(storage.getItem(KIND_KEY) ?? "{}");
    return typeof kept === "object" && kept !== null ? (kept as Kinds) : {};
  } catch {
    return {};
  }
}

/** Which league is on screen, as its kind is kept under. */
function leagueKind(storage: Kept, platform: TabProps["platform"]): string {
  const id =
    platform === "espn"
      ? storage.getItem(ESPN_CHOICE_KEY)
      : chosenLeague(storage, platform)?.leagueId;
  return `${platform}:${id ?? ""}`;
}

/** Keeps whether the league on screen is a guillotine one, as an answer about it says. */
export function rememberKind(
  storage: TabProps["storage"],
  platform: TabProps["platform"],
  guillotine: boolean,
): void {
  const league = leagueKind(storage, platform);
  // "No guillotine league" says nothing about best ball: what is known of that stays.
  const known = asPlay(kinds(storage)[league]);
  if (known !== null && (known === "guillotine") === guillotine) return;
  rememberPlay(storage, league, guillotine ? "guillotine" : "usual");
}

/** Keeps how a league is played. `league`: "sleeper:123". */
export function rememberPlay(storage: TabProps["storage"], league: string, play: Play): void {
  const known = kinds(storage);
  if (known[league] === asKept(play)) return;
  storage.setItem(KIND_KEY, JSON.stringify({ ...known, [league]: asKept(play) }));
}

export const NO_MOVES_KEY = "ontheclock.league.nomoves.v1";
const NO_MOVES_KEPT = 20;

/** Kept as "t" (no trades), "p" (no pickups) or "tp"; a league with moves has no entry. */
function noMovesKept(storage: TabProps["storage"]): Record<string, unknown> {
  try {
    const kept: unknown = JSON.parse(storage.getItem(NO_MOVES_KEY) ?? "{}");
    return typeof kept === "object" && kept !== null ? (kept as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

/** Keeps what a league's season can never hold (the newest 20 leagues), so the More list
 * opens with the rows it had. `league`: "sleeper:123". */
export function rememberNoMoves(storage: TabProps["storage"], league: string, no: NoMoves): void {
  const known = noMovesKept(storage);
  const code = `${no.trades ? "t" : ""}${no.pickups ? "p" : ""}`;
  if ((known[league] ?? "") === code) return;
  const rest = Object.entries(known).filter(([id]) => id !== league);
  const next = code === "" ? rest : [...rest, [league, code] as const].slice(-NO_MOVES_KEPT);
  try {
    storage.setItem(NO_MOVES_KEY, JSON.stringify(Object.fromEntries(next)));
  } catch {
    // Nowhere to keep it: the rows are right once the answer is in.
  }
}

/** What the season of the league on screen can never hold, as this device was last told. */
export function knownNoMoves(props: Pick<TabProps, "storage" | "platform">): NoMoves {
  const code = noMovesKept(props.storage)[leagueKind(props.storage, props.platform)];
  if (typeof code !== "string") return SOME_MOVES;
  return { trades: code.includes("t"), pickups: code.includes("p") };
}

/** How the league on screen is played, as this device was last told; `null`: it wasn't. */
export function knownPlay(props: {
  readonly storage: Kept;
  readonly platform: TabProps["platform"];
}): Play | null {
  return asPlay(kinds(props.storage)[leagueKind(props.storage, props.platform)]);
}

/** `null` while it isn't known. A failed read keeps what was known, else counts as a usual
 * league: a page is never hidden on a guess. `false` `check` asks nothing. */
export function usePlay(
  props: Pick<TabProps, "serverUrl" | "storage" | "fetch" | "token" | "platform">,
  check = true,
): Play | null {
  const { serverUrl, storage, fetch, token, platform } = props;
  const league = leagueKind(storage, platform);
  const id = league.slice(platform.length + 1) || null;
  // The answer is kept with the league it was for, so switching never shows the last one's.
  const [found, setFound] = useState<{ league: string; play: Play } | null>(null);
  useEffect(() => {
    if (!check) return undefined;
    let live = true;
    const say = (play: Play | null): void => {
      if (!live) return;
      const known = asPlay(kinds(storage)[league]);
      if (play !== null) rememberPlay(storage, league, play);
      setFound({ league, play: play ?? known ?? "usual" });
    };
    if (platform === "sleeper") {
      if (id === null) return undefined;
      void loadSleeperKind(fetch, serverUrl, token, id).then((found) => {
        if (live && found?.kind) rememberKeeps(storage, id, found.kind);
        // Before `say`: the rows are drawn again from what is kept. A failed read keeps it.
        if (live && found !== null) rememberNoMoves(storage, league, found.noMoves);
        say(found === null ? null : found.play);
      });
    } else {
      void loadEspnLeagues(fetch, serverUrl, token).then((result) => {
        if (result.kind !== "ok") return void say(null);
        const shown =
          id === null ? result.leagues[0] : result.leagues.find((k) => k.leagueId === id);
        // A league that is no longer listed, or a finished season's kept history, can't say
        // how it was played: what this device was told during the season stands.
        const silent = shown === undefined || (shown.seasonOver && !shown.guillotine);
        say(shown?.guillotine === true ? "guillotine" : silent ? null : "usual");
      });
    }
    return () => {
      live = false;
    };
  }, [check, league, fetch, serverUrl, token, storage]);
  return found?.league === league ? found.play : asPlay(kinds(storage)[league]);
}

/** Whether the league on screen is a guillotine one; as {@link usePlay}. */
export function useGuillotine(...asked: Parameters<typeof usePlay>): boolean | null {
  const play = usePlay(...asked);
  return play === null ? null : play === "guillotine";
}

/** True once the Sleeper league on screen is known to be a dynasty one. The page's own reads
 * say so (the gate before a tab, and {@link useGuillotine}), so nothing more is asked for. */
export function dynastyLeague(props: Pick<TabProps, "storage" | "platform">): boolean {
  const { storage, platform } = props;
  return platform === "sleeper" && isDynasty(storage, chosenLeague(storage, platform)?.leagueId);
}

/** A dynasty league trades on with the season over, unless it never could. */
export const stillTrades = (props: Pick<TabProps, "storage" | "platform">): boolean =>
  dynastyLeague(props) && !knownNoMoves(props).trades;
