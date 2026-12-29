/** How players do with and without a teammate (`/app/with-without/`, issue #2876). Without
 * a choice, the season's biggest differences, the person's own players first. */
import type { JSX } from "preact";
import { useEffect, useMemo, useState } from "preact/hooks";

import type { PlayerSplits, TopSplit, TopSplits } from "../core/api.gen";
import { searchForm } from "../core/finder";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { Loading } from "../league/Loading";
import { keyOf, type Yours } from "../milestones/yours-key";
import { PlayerOpener, TapName } from "../player/Tap";
import { PageHeader } from "../site/PageHeader";
import { focusHeading } from "../site/AgainButton";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { PicturesFrom } from "../ui/pics";
import { SiteFooter } from "../ui/SiteNav";
import { Chosen } from "./Chosen";
import { loadSplits, loadTop, type Read, type SplitsPlace } from "./load";
import { Bars, tapOf, Who } from "./Rows";
import { useHold } from "../ui/hold";

export const HEADING = "With and without";
const LINE = "How a player does when a teammate is out.";
/** Rows drawn before the search narrows them. */
const SHOWN = 25;

export interface WithWithoutAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  /** The address's `?p=&with=`. */
  readonly search: string;
  readonly onAddress: (search: string) => void;
}

interface Choice {
  readonly player: string;
  readonly mate: string;
}

function chosenIn(search: string): Choice {
  const query = new URLSearchParams(search);
  return { player: query.get("p") ?? "", mate: query.get("with") ?? "" };
}

const address = ({ player, mate }: Choice): string =>
  player === "" ? "" : `?${new URLSearchParams(mate ? { p: player, with: mate } : { p: player })}`;

/** The person's players first, each group as the server ordered it. */
export function yoursFirst(rows: readonly TopSplit[], yours: Yours | null): readonly TopSplit[] {
  if (yours === null) return rows;
  const mine = (row: TopSplit): boolean =>
    yours.keys.has(keyOf({ name: row.player.name, team: row.player.team }));
  return [...rows.filter(mine), ...rows.filter((row) => !mine(row))];
}

/** `undefined` while the league is read. */
function useYours(props: WithWithoutAppProps): Yours | null | undefined {
  const [yours, setYours] = useState<Yours | null | undefined>(undefined);
  useEffect(() => {
    let live = true;
    void import("../milestones/yours")
      .then((module) => module.loadYours(props.storage, props.fetch, props.serverUrl))
      .then(
        (found) => live && setYours(found),
        () => live && setYours(null),
      );
    return () => {
      live = false;
    };
  }, []);
  return yours;
}

/** `null` while reading; `ask` with `""` asks nothing. */
function useRead<T>(ask: string, reading: () => Promise<Read<T>>, attempt: number): Read<T> | null {
  const [got, setGot] = useState<{ readonly ask: string; readonly read: Read<T> } | null>(null);
  useEffect(() => {
    let live = true;
    setGot(null);
    if (ask !== "") void reading().then((read) => live && setGot({ ask, read }));
    return () => {
      live = false;
    };
  }, [ask, attempt]);
  return got?.ask === ask ? got.read : null;
}

export function WithWithoutApp(props: WithWithoutAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [attempt, setAttempt] = useState(0);
  const [choice, setChoice] = useState(() => chosenIn(props.search));
  const place: SplitsPlace = {
    fetch: props.fetch,
    serverUrl: props.serverUrl,
    token,
    platform: "sleeper",
    storage,
    leagueId: "",
  };
  const top = useRead<TopSplits>(`top ${token}`, () => loadTop(place), attempt);
  const one = useRead<PlayerSplits>(
    choice.player && `${choice.player} ${token}`,
    () => loadSplits(place, choice.player),
    attempt,
  );
  const locked = top !== null && "problem" in top && top.key === true;
  const signedOut = useSignedOut(token, locked);
  const choose = (next: Choice): void => {
    setChoice(next);
    props.onAddress(address(next));
  };
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
  };
  if (signedOut) return <SignInPage page="with-without" wrongKey={locked} onKey={useKey} />;
  return (
    <div class="ots-frame">
      {/* No league of the page's own: the view asks the chosen league, or none. */}
      <PlayerOpener platform="sleeper">
        <PicturesFrom platform="sleeper">
          <PageHeader page={null} title={HEADING} line={LINE} />
          <div class="ots-page otww">
            <One
              asked={choice.player !== ""}
              read={one}
              mate={choice.mate}
              onMate={(mate) => choose({ player: choice.player, mate })}
              onRetry={() => setAttempt((n) => n + 1)}
            />
            <List
              props={props}
              top={top}
              onChoose={choose}
              onRetry={() => setAttempt((n) => n + 1)}
            />
          </div>
          <SiteFooter current="/app/with-without/" />
        </PicturesFrom>
      </PlayerOpener>
    </div>
  );
}

function One(props: {
  readonly asked: boolean;
  readonly read: Read<PlayerSplits> | null;
  readonly mate: string;
  readonly onMate: (playerId: string) => void;
  readonly onRetry: () => void;
}): JSX.Element | null {
  const { read } = props;
  if (!props.asked) return null;
  if (read === null) return <Loading>Reading his games…</Loading>;
  if ("problem" in read) {
    return <Problem what="his games" message={read.problem} onRetry={props.onRetry} />;
  }
  return <Chosen splits={read.found} mate={props.mate} onMate={props.onMate} />;
}

function List(props: {
  readonly props: WithWithoutAppProps;
  readonly top: Read<TopSplits> | null;
  readonly onChoose: (choice: Choice) => void;
  readonly onRetry: () => void;
}): JSX.Element {
  const { top } = props;
  const yours = useYours(props.props);
  const [typed, setTyped] = useState("");
  const rows = useMemo(
    () => (top !== null && "found" in top ? yoursFirst(top.found.rows, yours ?? null) : []),
    [top, yours],
  );
  const hold = useHold(top !== null, yours !== undefined);
  if (top === null || hold) return <Loading>Reading this season's games…</Loading>;
  if ("problem" in top) {
    return <Problem page what="the splits" message={top.problem} onRetry={props.onRetry} />;
  }
  if (top.found.closed !== null) return <p class="ots-card otww-note">{top.found.closed}</p>;
  const wanted = searchForm(typed);
  const found = rows.filter((row) => searchForm(row.player.name).includes(wanted)).slice(0, SHOWN);
  return (
    <section class="ots-card otww-card" aria-labelledby="otww-all">
      <h2 id="otww-all">Biggest differences this season</h2>
      <label class="otww-find">
        Find a player
        <input type="search" value={typed} onInput={(e) => setTyped(e.currentTarget.value)} />
      </label>
      {found.length === 0 && <p class="otww-note">Nobody by that name is on this list.</p>}
      <ul class="otsp-list otww-rows">
        {found.map((row) => (
          <li key={row.player.playerId} class="otsp">
            <Who player={row.player} platform="sleeper" />
            <p class="otww-mate">
              With and without <TapName player={tapOf(row.teammate.player, "sleeper")} />
            </p>
            <Bars split={row.teammate} />
            <button
              type="button"
              class="ot-btn"
              aria-label={`Every game of ${row.player.name}`}
              onClick={() => {
                props.onChoose({
                  player: row.player.playerId,
                  mate: row.teammate.player.playerId,
                });
                window.scrollTo?.({ top: 0 });
                // His games open at the top, far from this button: the keyboard goes there too.
                focusHeading();
              }}
            >
              Every game
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
