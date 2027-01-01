/**
 * The Steady page (issue #2229): how often each player has given a good week so far, or
 * last season until this one has a list (issue #2780). Read-only, counts only; it says
 * nothing about next week.
 */
import type { JSX } from "preact";
import { KeptLine, useLast } from "../site/use-kept";
import { PlayerOpener } from "../player/Tap";
import { useRef, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { KeyForm, SignInRanOut } from "../site/KeyForm";
import { loadSetupWithLeague, sleeperUserOf } from "../site/league-link";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SiteFooter } from "../ui/SiteNav";
import {
  countedLine,
  loadSteady,
  POSITIONS,
  topLine,
  type Loaded,
  type Position,
  type SteadyFetch,
} from "./load";
import { SteadyList } from "./SteadyPage";
import { Loading } from "../league/Loading";
import { useKeptPlace } from "../site/AgainButton";

export const HEADING = "Steady or up and down";

export interface SteadyAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: SteadyFetch;
}

function useList(
  props: SteadyAppProps,
  token: string,
  position: Position,
  season: number | null,
  attempt: number,
) {
  const { serverUrl, storage, fetch } = props;
  const setup = loadSetupWithLeague(storage);
  const user = sleeperUserOf(storage) ?? "";
  return useLast<Loaded>({
    storage,
    token,
    what: "steady",
    of: JSON.stringify([setup, user, position, season]),
    read: () => loadSteady(fetch, serverUrl, token, setup, user, position, season),
    again: [fetch, serverUrl, attempt],
  });
}

/** The switch goes away while the other season is read, and comes back with it. */
function SeasonButton(props: {
  readonly season: number;
  readonly pressed: boolean;
  readonly onSeason: (season: number) => void;
}): JSX.Element {
  const ref = useRef<HTMLButtonElement>(null);
  const what = `season ${props.season}`;
  useKeptPlace(what, ref);
  return (
    <button
      ref={ref}
      type="button"
      data-asks={what}
      aria-pressed={props.pressed}
      onClick={() => props.onSeason(props.season)}
    >
      {props.season}
    </button>
  );
}

/** The season the list is of, with a switch once this one and last both have a list. */
function Season(props: {
  list: Extract<Loaded, { kind: "ok" }>["list"];
  onSeason: (season: number) => void;
}): JSX.Element | null {
  const { season, seasons } = props.list;
  if (season === null || seasons.length === 0) return null;
  return (
    <div class="ostd-season">
      <h2>{season} season</h2>
      {seasons.length > 1 && (
        <div class="ot-seg" role="group" aria-label="Season">
          {seasons.map((one) => (
            <SeasonButton
              key={one}
              season={one}
              pressed={one === season}
              onSeason={props.onSeason}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function Body(props: {
  loaded: Loaded | null;
  onKey: (key: string) => void;
  onRetry: () => void;
  onSeason: (season: number) => void;
}): JSX.Element {
  const { loaded } = props;
  if (loaded === null) return <Loading shape="rows">Counting games…</Loading>;
  if (loaded.kind === "needs-key")
    return <KeyForm wrongKey={loaded.wrongKey} onKey={props.onKey} />;
  if (loaded.kind === "problem")
    return <Problem page what="these players" message={loaded.message} onRetry={props.onRetry} />;
  // Before the season's first week a league that can't be read is no fault to report.
  const unread = loaded.unread === true && loaded.list.started;
  const counted = countedLine(loaded.list);
  return (
    <>
      {!loaded.league && (unread || !loaded.unread) && (
        <p class="ostd-key">
          {unread ? (
            "Your league can't be read right now, so this lists every player."
          ) : (
            <a href="/app/league/">Open your league to see your own players</a>
          )}
        </p>
      )}
      <Season list={loaded.list} onSeason={props.onSeason} />
      {counted !== null && <p class="ostd-key">{counted}</p>}
      <SteadyList key={loaded.list.season} list={loaded.list} />
    </>
  );
}

export function SteadyApp(props: SteadyAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [position, setPosition] = useState<Position>("RB");
  const [season, setSeason] = useState<number | null>(null);
  const [attempt, setAttempt] = useState(0);
  const { loaded, kept } = useList(props, token, position, season, attempt);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    setAttempt((n) => n + 1);
  };
  return (
    <div class="ots-frame">
      <PlayerOpener platform="sleeper">
        <PageHeader
          page={null}
          title={HEADING}
          line={topLine(loaded?.kind === "ok" ? loaded.list : null)}
        />
        <SignInRanOut />
        <div class="ot-seg ostd-positions" role="group" aria-label="Position">
          {POSITIONS.map((one) => (
            <button
              key={one}
              type="button"
              aria-pressed={one === position}
              onClick={() => setPosition(one)}
            >
              {one}
            </button>
          ))}
        </div>
        <KeptLine shown={kept} what="these players" onRetry={() => setAttempt((n) => n + 1)} />
        <Body
          loaded={loaded}
          onKey={useKey}
          onRetry={() => setAttempt((n) => n + 1)}
          onSeason={setSeason}
        />
        <SiteFooter />
      </PlayerOpener>
    </div>
  );
}
