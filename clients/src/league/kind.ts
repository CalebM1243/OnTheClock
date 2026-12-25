/** Whether the league on screen is a guillotine one, for the More list and the pages that
 * need head-to-head games (issue #1465). The last answer is kept on the device, so the
 * menu opens with the rows it had and does not jump. */
import { useEffect, useState } from "preact/hooks";

import { ESPN_CHOICE_KEY, loadChoice, loadEspnLeagues, loadSleeperKind } from "./load";
import { isDynasty, rememberKind as rememberKeeps } from "../site/league-kind";
import type { TabProps } from "./types";

export const KIND_KEY = "ontheclock.league.guillotine.v1";

type Kinds = Record<string, boolean>;

function kinds(storage: TabProps["storage"]): Kinds {
  try {
    const kept: unknown = JSON.parse(storage.getItem(KIND_KEY) ?? "{}");
    return typeof kept === "object" && kept !== null ? (kept as Kinds) : {};
  } catch {
    return {};
  }
}

/** Which league is on screen, as its kind is kept under. */
function leagueKind(storage: TabProps["storage"], platform: TabProps["platform"]): string {
  const id =
    platform === "sleeper" ? loadChoice(storage)?.leagueId : storage.getItem(ESPN_CHOICE_KEY);
  return `${platform}:${id ?? ""}`;
}

/** Keeps the kind of the league on screen, as an answer about it says. */
export function rememberKind(
  storage: TabProps["storage"],
  platform: TabProps["platform"],
  guillotine: boolean,
): void {
  const known = kinds(storage);
  const league = leagueKind(storage, platform);
  if (known[league] === guillotine) return;
  storage.setItem(KIND_KEY, JSON.stringify({ ...known, [league]: guillotine }));
}

/** `null` while it isn't known. A failed read keeps what was known, else counts as a usual
 * league: a page is never hidden on a guess. `false` `check` asks nothing. */
export function useGuillotine(
  props: Pick<TabProps, "serverUrl" | "storage" | "fetch" | "token" | "platform">,
  check = true,
): boolean | null {
  const { serverUrl, storage, fetch, token, platform } = props;
  const league = leagueKind(storage, platform);
  const id = league.slice(platform.length + 1) || null;
  // The answer is kept with the league it was for, so switching never shows the last one's.
  const [found, setFound] = useState<{ league: string; guillotine: boolean } | null>(null);
  useEffect(() => {
    if (!check) return undefined;
    let live = true;
    const say = (guillotine: boolean | null): void => {
      if (!live) return;
      const known = kinds(storage);
      if (guillotine !== null)
        storage.setItem(KIND_KEY, JSON.stringify({ ...known, [league]: guillotine }));
      setFound({ league, guillotine: guillotine ?? known[league] ?? false });
    };
    if (platform === "sleeper") {
      if (id === null) return undefined;
      void loadSleeperKind(fetch, serverUrl, token, id).then((found) => {
        if (live && found?.kind) rememberKeeps(storage, id, found.kind);
        say(found === null ? null : found.guillotine);
      });
    } else {
      void loadEspnLeagues(fetch, serverUrl, token).then((result) => {
        if (result.kind !== "ok") return void say(null);
        const shown = result.leagues.find((k) => k.leagueId === id) ?? result.leagues[0];
        say(shown?.guillotine === true);
      });
    }
    return () => {
      live = false;
    };
  }, [check, league, fetch, serverUrl, token, storage]);
  if (found?.league === league) return found.guillotine;
  return kinds(storage)[league] ?? null;
}

/** True once the Sleeper league on screen is known to be a dynasty one. The page's own reads
 * say so (the gate before a tab, and {@link useGuillotine}), so nothing more is asked for. */
export function dynastyLeague(props: Pick<TabProps, "storage" | "platform">): boolean {
  const { storage, platform } = props;
  return platform === "sleeper" && isDynasty(storage, loadChoice(storage)?.leagueId);
}
