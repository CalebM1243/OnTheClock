/** "Your running backs", for someone signed in with a league: nobody else sees it, and the
 * public page is the same without it. */
import type { JSX } from "preact";
import { useEffect, useMemo, useState } from "preact/hooks";

import type { HandcuffTeam, TradeLeagueOut } from "../core/api.gen";
import { FREE, ownersOf } from "../core/owners";
import { loadRemembered, type TextStore } from "../dashboard/remembered";
import { loadChoice } from "../league/load";
import { Loading } from "../league/Loading";
import { loadTradeLeague } from "../league/trade-load";
import { loadSetupWithLeague } from "../site/league-link";
import { Tap, TapName, withNames, type PlayerLeague } from "../player/Tap";
import { Problem } from "../site/Problem";
import { useSignedOut } from "../site/SignInGate";
import { PicturesFrom } from "../ui/pics";
import { loadList, type ListFetch } from "./load";
import { backupOwner, yourBacks, type Yours } from "./yours";

export const TITLE = "Your running backs";
export const ESPN_AGE = "As of the last time your league was read on ESPN.";

export interface YoursProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: ListFetch;
}

export interface MyLeague {
  readonly platform: string;
  /** Which league it is, so that a player's view has its numbers. */
  readonly at: PlayerLeague;
  readonly league: TradeLeagueOut;
  /** The list with each back's Sleeper id, which the drawn page leaves out. */
  readonly teams: readonly HandcuffTeam[];
}

export type MyState =
  | { readonly kind: "none" }
  | { readonly kind: "loading" }
  | { readonly kind: "problem"; readonly message: string; readonly retry: () => void }
  | ({ readonly kind: "ok" } & MyLeague);

const NONE: MyState = { kind: "none" };

/** The chosen league's rosters, for someone signed in; "none" for everyone else. */
export function useMyLeague(props: YoursProps): MyState {
  const { serverUrl, storage, fetch } = props;
  const [token] = useState(() => loadRemembered(storage).token);
  const signedOut = useSignedOut(token, false);
  const [{ source }] = useState(() => loadSetupWithLeague(storage));
  const platform = source.kind === "typed" || signedOut ? null : source.kind;
  const leagueId = source.kind === "typed" ? null : source.id;
  // Loading from the very first draw where there is a league to read: a card that is nothing
  // for one frame takes the room away and gives it back, and the page jumps twice.
  const [state, setState] = useState<MyState>(() =>
    platform === null || leagueId === null ? NONE : { kind: "loading" },
  );
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (platform === null || leagueId === null) {
      setState(NONE);
      return;
    }
    let live = true;
    setState({ kind: "loading" });
    const choice = loadChoice(storage);
    const username = choice?.leagueId === leagueId ? choice.username : null;
    void Promise.all([
      loadTradeLeague(fetch, serverUrl, token, platform, leagueId, username),
      loadList(fetch, serverUrl),
    ]).then(([read, list]) => {
      if (!live) return;
      const retry = () => setAttempt((n) => n + 1);
      // A finished season, one not begun, or a key the server no longer takes: no card.
      const early = read.kind === "problem" && read.waiting === true;
      if (read.kind === "over" || read.kind === "needs-key" || early) setState(NONE);
      else if (read.kind !== "ok") setState({ kind: "problem", message: read.message, retry });
      else if (list === null) setState(NONE);
      else {
        const at = { platform, leagueId, username: username ?? "" };
        setState({ kind: "ok", platform, at, league: read.league, teams: list.teams });
      }
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, storage, token, platform, leagueId, attempt]);
  return state;
}

/** Who has each club's backup, by the club's code; nothing for a club it can't be said of. */
export function useBackupWords(mine: MyState): ReadonlyMap<string, string> {
  return useMemo(() => {
    const words = new Map<string, string>();
    if (mine.kind !== "ok") return words;
    const owners = ownersOf(mine.league, mine.platform);
    for (const team of mine.teams) {
      const who = backupOwner(owners, team);
      if (who !== null) words.set(team.team, who);
    }
    return words;
  }, [mine]);
}

function Row({ row, at }: { readonly row: Yours; readonly at: PlayerLeague }): JSX.Element {
  const free = row.who === FREE;
  const other = row.other === null ? null : { ...row.other, at };
  return (
    <li class="oth-mine ot-taps">
      <Tap player={{ ...row.man, at }} size="s" />
      <div class="oth-mine-words">
        <b>{row.back}</b>
        {row.note !== null ? (
          <span>{withNames(row.note, [other])}</span>
        ) : (
          <span>
            Backup: {other === null ? row.backup : <TapName player={other} />}
            {row.who === null ? null : <span class="oth-who-has"> · {row.who}</span>}
          </span>
        )}
        {free && row.backup !== null ? (
          <a href={`/app/league/#player/${encodeURIComponent(row.backup)}`}>See him on Waivers</a>
        ) : null}
      </div>
    </li>
  );
}

/** Reads the league and hands the page the card and each backup's word. Its own file's
 * code is fetched only for someone signed in (HandcuffsApp.tsx). */
export function Reader(props: YoursProps & { readonly onRead: (read: Read) => void }): null {
  const mine = useMyLeague(props);
  const words = useBackupWords(mine);
  useEffect(() => props.onRead({ card: <YoursCard mine={mine} />, words }), [mine, words]);
  return null;
}

/** What the page draws of it. */
export interface Read {
  readonly card: JSX.Element;
  readonly words: ReadonlyMap<string, string>;
}

function YoursCard({ mine }: { readonly mine: MyState }): JSX.Element | null {
  const rows = useMemo(
    () => (mine.kind === "ok" ? yourBacks(mine.league, mine.platform, mine.teams) : []),
    [mine],
  );
  if (mine.kind === "loading") {
    return (
      <div class="oth-yours-room">
        <Loading shape="card">Reading your league…</Loading>
      </div>
    );
  }
  if (mine.kind === "problem") {
    return <Problem what="your running backs" message={mine.message} onRetry={mine.retry} />;
  }
  // Before the draft there are no backs, and so no card.
  if (rows.length === 0 || mine.kind !== "ok") return null;
  return (
    <section class="ots-card oth-card" aria-labelledby="oth-yours">
      <h2 id="oth-yours">{TITLE}</h2>
      <PicturesFrom platform={mine.platform}>
        <ul class="oth-list oth-mine-list">
          {rows.map((row) => (
            <Row key={row.back} row={row} at={mine.at} />
          ))}
        </ul>
      </PicturesFrom>
      {mine.platform === "espn" ? <p class="oth-small">{ESPN_AGE}</p> : null}
    </section>
  );
}
