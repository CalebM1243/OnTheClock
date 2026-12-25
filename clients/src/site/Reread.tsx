/** Keeps a saved Sleeper league up to date (#1508). Loaded by RereadLater. */
import { useEffect, useRef } from "preact/hooks";

import type { LeagueFormat } from "../core/api.gen";
import { readLeague, type KeepersFetch } from "../keepers/load";
import type { TextStore } from "../dashboard/remembered";
import { newsOf, readKey, rememberRead, wantsRead, words } from "./last-read";
import { knownUser, USERNAME, type LeagueBarProps, type PartProps } from "./LeagueBar";
import { setupFromSleeper, type LeagueSetup } from "./league-setup";
import { loadReady, rememberFacts } from "./ready";

/** The leagues already read again since the page was opened, per browser store. */
const readAgain = new WeakMap<TextStore, Set<string>>();

/** The league to read again on this opening, with the name to read it by; null for none. */
function dueRead({ setup, storage }: LeagueBarProps): { key: string; user: string } | null {
  const key = readKey(setup.source);
  if (key === null || readAgain.get(storage)?.has(key) === true) return null;
  if (!wantsRead(storage, setup, loadReady(storage).facts[key])) return null;
  if (setup.source.kind !== "sleeper") return null;
  const user = knownUser(storage, setup.source.id);
  // A Sleeper setup without its lineup is read by SleeperRefresh instead.
  return setup.formatRead && USERNAME.test(user) ? { key, user } : null;
}

/** Take over what a later read says that nobody changed here since the read before. */
function takeNews(props: PartProps, patch: Partial<LeagueSetup>, league: LeagueFormat): void {
  const key = readKey(props.setup.source) ?? "";
  const news = newsOf(props.storage, props.setup, patch);
  rememberRead(props.storage, patch, league.drafted);
  rememberFacts(props.storage, key, {
    teams: league.leagueTeams ?? league.teams,
    dateMs: league.draftDate,
    readAt: Date.now(),
    drafted: league.drafted,
  });
  props.onFacts();
  // The league's real size and kind, and the picks of its rookie draft, are never the
  // person's: taken without a word.
  const { leagueTeams, formatName } = patch;
  const more: Partial<LeagueSetup> = {
    rookie: patch.rookie,
    ...(leagueTeams === undefined ? {} : { leagueTeams }),
    ...(formatName === undefined ? {} : { formatName }),
  };
  const moved = Object.entries(more).some(
    ([key, value]) => words(props.setup[key as keyof LeagueSetup]) !== words(value),
  );
  const said = Object.keys(news).length > 0;
  if (moved || said) props.set({ ...news, ...more });
  if (!said) return;
  props.say(
    news.slot === undefined || news.slot === 0
      ? "Your settings were updated from your Sleeper league."
      : `Sleeper has your draft spot: pick ${news.slot}.`,
  );
}

/** The saved league, read again once when a prep page opens and its last read is old or
 * came before the draft order. A failed read changes nothing. */
export function Reread(props: PartProps): null {
  const latest = useRef(props);
  latest.current = props;
  useEffect(() => {
    const due = dueRead(latest.current);
    if (due === null) return;
    const { storage, fetch, serverUrl, token } = latest.current;
    readAgain.set(storage, (readAgain.get(storage) ?? new Set<string>()).add(due.key));
    const id = due.key.slice(due.key.indexOf(":") + 1);
    let live = true;
    const take = (patch: Partial<LeagueSetup>, league: LeagueFormat): void => {
      if (live && readKey(latest.current.setup.source) === due.key) {
        takeNews(latest.current, patch, league);
      }
    };
    void readLeague(fetch as KeepersFetch, serverUrl, token, id, due.user, 0).then((got) => {
      if (got.kind !== "ok") return;
      take(setupFromSleeper(got.value.league, id, got.value.leagueName), got.value.league);
    });
    return () => {
      live = false;
    };
  }, []);
  return null;
}
