/**
 * "Lately", at the top of Trades and pickups (issue #2045): the league's newest adds,
 * drops and trades, a day to a heading. Where ESPN's moves come without times (an older
 * extension), they go by week. A move not seen on this device before has a dot, said as "new".
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { ActivityOut, ActivitySideOut, LeagueActivity } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { ProblemRow } from "../site/Problem";
import { loadActivity, type LoadedActivity } from "./activity-load";
import type { LeagueFetch, Platform } from "./load";
import { LatelyMove } from "./lately-move";
import type { TeamNames } from "./names";
import { ShowAll } from "./ShowAll";

const FIRST = 5;

type Filter = "all" | "trades" | "added" | "dropped";

const FILTERS: readonly { id: Filter; label: string; none: string }[] = [
  { id: "all", label: "All", none: "No adds, drops or trades yet." },
  { id: "trades", label: "Trades", none: "No trades lately." },
  { id: "added", label: "Added", none: "Nobody was added lately." },
  { id: "dropped", label: "Dropped", none: "Nobody was dropped lately." },
];

const passes = (move: ActivityOut, filter: Filter): boolean => {
  if (filter === "all") return true;
  if (filter === "trades") return move.kind === "trade";
  const moved = (side: ActivitySideOut): number =>
    (filter === "added" ? side.gets : side.gives).length;
  return move.kind !== "trade" && move.sides.some((side) => moved(side) > 0);
};

/** What tells one move from another: the sites give no id we keep. */
const signature = (move: ActivityOut): string =>
  [
    move.at ?? `w${move.week}`,
    ...move.sides.map(
      (s) =>
        `${s.team}:${s.gets.map((p) => p.playerId).join()}-${s.gives.map((p) => p.playerId).join()}`,
    ),
  ].join("|");

/** The moves not seen on this device before (none on the first look), and marks all
 * of them seen. */
function newSince(store: TextStore, key: string, moves: readonly ActivityOut[]): Set<string> {
  const now = moves.map(signature);
  let before: unknown = null;
  try {
    before = JSON.parse(store.getItem(key) ?? "null");
    store.setItem(key, JSON.stringify(now));
  } catch {
    // No room, or private browsing: nothing is marked.
  }
  if (!Array.isArray(before)) return new Set();
  const seen = new Set(before);
  return new Set(now.filter((one) => !seen.has(one)));
}

const date = (at: Date, days = 0): Date =>
  new Date(at.getFullYear(), at.getMonth(), at.getDate() - days);

/** "Today", "Yesterday", "Tuesday, December 22", in the reader's own time zone; a week
 * where the move has no time. */
export function dayHeading(move: Pick<ActivityOut, "at" | "week">, now: number): string {
  if (move.at === null) return `Week ${move.week}`;
  const day = date(new Date(move.at)).getTime();
  if (day === date(new Date(now)).getTime()) return "Today";
  if (day === date(new Date(now), 1).getTime()) return "Yesterday";
  return new Date(move.at).toLocaleDateString("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
  });
}

/** What an ESPN list reaches: without times, finished weeks; with them, the last read. */
export function espnNote(activity: LeagueActivity, now: number): string {
  const readAt = activity.readAt;
  if (activity.moves.every((move) => move.at === null)) {
    return "ESPN gives no times for moves, so they're listed by week, once the week is over.";
  }
  if (readAt === null) return "As of the last read of your league on ESPN.";
  const day = dayHeading({ at: readAt, week: 0 }, now);
  const time = new Date(readAt).toLocaleTimeString("en-US", {
    hour: "numeric",
    minute: "2-digit",
  });
  const when = day === "Today" || day === "Yesterday" ? day.toLowerCase() : `on ${day}`;
  return `As of the last read of your league on ESPN, ${when} at ${time}.`;
}

/** A list for each day, so that two columns read across within it. "Show all" counts the
 * rows through them all (ui/added-rows). */
function Days(props: {
  readonly moves: readonly ActivityOut[];
  readonly names: TeamNames;
  readonly now: number;
  readonly fresh: ReadonlySet<string>;
}): JSX.Element {
  const days: { heading: string; moves: ActivityOut[] }[] = [];
  for (const move of props.moves) {
    const heading = dayHeading(move, props.now);
    const last = days[days.length - 1];
    if (last?.heading === heading) last.moves.push(move);
    else days.push({ heading, moves: [move] });
  }
  return (
    <div class="otl-lately-days">
      {days.map((day) => (
        <section key={day.heading}>
          <h3 class="otl-lately-day">{day.heading}</h3>
          <ol class="otl-lately-list">
            {day.moves.map((move) => (
              <LatelyMove
                key={signature(move)}
                move={move}
                names={props.names}
                fresh={props.fresh.has(signature(move))}
              />
            ))}
          </ol>
        </section>
      ))}
    </div>
  );
}

function List(props: {
  readonly activity: LeagueActivity;
  readonly platform: Platform;
  readonly names: TeamNames;
  readonly now: number;
  readonly fresh: ReadonlySet<string>;
}): JSX.Element {
  const [filter, setFilter] = useState<Filter>("all");
  const shown = props.activity.moves.filter((move) => passes(move, filter));
  return (
    <>
      {props.platform === "espn" && <p class="otl-note">{espnNote(props.activity, props.now)}</p>}
      <div class="otl-lately-tabs" role="group" aria-label="Kind of move">
        {FILTERS.map((one) => (
          <button
            key={one.id}
            type="button"
            aria-pressed={one.id === filter}
            onClick={() => setFilter(one.id)}
          >
            {one.label}{" "}
            <span class="otl-lately-count">
              {props.activity.moves.filter((move) => passes(move, one.id)).length}
            </span>
          </button>
        ))}
      </div>
      <div aria-live="polite">
        {shown.length === 0 ? (
          <p>{FILTERS.find((one) => one.id === filter)?.none}</p>
        ) : (
          <ShowAll key={filter} items={shown} what="moves" first={FIRST} kept="newest">
            {(moves) => <Days {...props} moves={moves} />}
          </ShowAll>
        )}
      </div>
    </>
  );
}

export interface LatelyProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly names: TeamNames;
  readonly storage: TextStore;
  readonly now: () => number;
  /** The answer, where it was asked for with the page's own and is here already. */
  readonly first?: LoadedActivity | undefined;
}

interface Read {
  readonly loaded: LoadedActivity;
  readonly fresh: ReadonlySet<string>;
}

function useActivity(props: LatelyProps): { read: Read | null; again: () => void } {
  const { serverUrl, fetch, token, platform, leagueId, storage } = props;
  const seen = (loaded: LoadedActivity): Read => {
    const key = `otc.lately.seen.${platform}.${leagueId}`;
    return {
      loaded,
      fresh: loaded.kind === "ok" ? newSince(storage, key, loaded.activity.moves) : new Set(),
    };
  };
  const [read, setRead] = useState<Read | null>(() =>
    props.first === undefined ? null : seen(props.first),
  );
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (props.first !== undefined && attempt === 0) return undefined;
    let live = true;
    setRead(null);
    void loadActivity(fetch, serverUrl, token, platform, leagueId).then((loaded) => {
      if (live) setRead(seen(loaded));
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, storage, attempt]);
  return { read, again: () => setAttempt((n) => n + 1) };
}

/** Nothing where the site has no such list (Yahoo) or the server says there is none:
 * the rest of the page says why. */
export function Lately(props: LatelyProps): JSX.Element | null {
  const { read, again } = useActivity(props);
  if (props.platform === "yahoo") return null;
  const loaded = read?.loaded;
  if (loaded !== undefined && loaded.kind !== "ok" && loaded.kind !== "problem") return null;
  return (
    <section class="ots-card otl-lately" aria-labelledby="otl-lately-title">
      <h2 id="otl-lately-title" data-page-heading>
        Lately
      </h2>
      {read === null && <p class="otl-note">Reading the newest moves…</p>}
      {loaded?.kind === "problem" && (
        <ProblemRow part="The newest moves" message={loaded.message} onRetry={again} quiet />
      )}
      {loaded?.kind === "ok" && (
        <List
          activity={loaded.activity}
          platform={props.platform}
          names={props.names}
          now={props.now()}
          fresh={read?.fresh ?? new Set()}
        />
      )}
    </section>
  );
}
