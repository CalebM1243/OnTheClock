/** /app/nfl-playoffs/ (#2222): the NFL playoffs round by round, with scores, each game's
 * best players and the person's own. */
import { useEffect, useState } from "preact/hooks";
import type { JSX } from "preact";

import type { NflPlayoffsOut, PlayoffMyPlayersOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { myUsername } from "../league/league-count";
import { Loading } from "../league/Loading";
import { Empty } from "../site/Empty";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { BracketView } from "./BracketView";
import { loadBracket, loadMine, type BracketFetch, type LoadedBracket } from "./load";
import { WAITING } from "./words";

export interface BracketProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: BracketFetch;
}

export const LIVE_MS = 30_000;
const QUIET_MS = 10 * 60_000;

/** How long until the page asks again: half a minute while a game is on or due. */
export function askAgainIn(playoffs: NflPlayoffsOut, now: number): number {
  const live = playoffs.rounds
    .flatMap((r) => r.games)
    .some(
      (g) =>
        g.state === "on" ||
        (g.state === "before" && g.kickoff !== null && Date.parse(g.kickoff) - now < LIVE_MS),
    );
  return live ? LIVE_MS : QUIET_MS;
}

export function BracketApp({ serverUrl, storage, fetch }: BracketProps): JSX.Element {
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [loaded, setLoaded] = useState<LoadedBracket | null>(null);
  const [mine, setMine] = useState<PlayoffMyPlayersOut | null>(null);
  const [round, setRound] = useState(0);
  useEffect(() => {
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const read = async (): Promise<void> => {
      const next = await loadBracket(fetch, serverUrl, token);
      if (!live) return;
      // A later read that fails leaves the scores last read on the page.
      setLoaded((was) => (next.kind === "problem" && was?.kind === "ok" ? was : next));
      if (next.kind === "needs-key") return;
      const wait = next.kind === "ok" ? askAgainIn(next.playoffs, Date.now()) : QUIET_MS;
      timer = setTimeout(() => void read(), wait);
    };
    setLoaded(null);
    void read();
    void loadMine(fetch, serverUrl, token, myUsername(storage)).then((found) => {
      if (live) setMine(found);
    });
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [fetch, serverUrl, token, storage, round]);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    setRound((n) => n + 1);
  };
  const needsKey = loaded?.kind === "needs-key";
  if (useSignedOut(token, needsKey))
    return <SignInPage page="nfl-playoffs" wrongKey={needsKey && loaded.wrongKey} onKey={useKey} />;
  return (
    <div class="ots-frame">
      <PageHeader page="nfl-playoffs" line="Every round, its scores and its best players." />
      {loaded === null && <Loading>Reading the playoffs…</Loading>}
      {loaded?.kind === "problem" && (
        <Problem
          page
          what="the playoff bracket"
          message={loaded.message}
          onRetry={() => setRound((n) => n + 1)}
        />
      )}
      {loaded?.kind === "ok" && (
        <>
          {loaded.playoffs.status === "waiting" ? (
            <Empty heading="Not set yet">{WAITING}</Empty>
          ) : (
            <BracketView playoffs={loaded.playoffs} mine={mine} />
          )}
          <a class="nb-pool" href="/app/playoff-pool/">
            Playing a playoff pool? See who should score most.
          </a>
        </>
      )}
      <SiteFooter />
    </div>
  );
}
