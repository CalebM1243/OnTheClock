/**
 * "Lately", at the top of Trades and pickups (issue #2045): the league's newest adds,
 * drops and trades, a day to a heading. ESPN gives its moves no times, so there they go
 * by week. A move not seen on this device before has a dot, said as "new".
 */
import { Fragment, type ComponentChildren, type JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { ActivityOut, ActivitySideOut, CardPlayerOut, LeagueActivity } from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import type { TextStore } from "../dashboard/remembered";
import { TapName } from "../player/Tap";
import { ProblemRow } from "../site/Problem";
import { TeamDisc } from "../site/TeamDisc";
import { loadActivity, type LoadedActivity } from "./activity-load";
import type { LeagueFetch, Platform } from "./load";
import { teamLabel, type TeamNames } from "./names";
import { ShowAll } from "./ShowAll";
import { Figure } from "./TeamRow";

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

/** "a", "a and b", "a, b and c". */
function together(items: readonly ComponentChildren[]): ComponentChildren {
  return items.map((item, i) => (
    <Fragment key={i}>
      {i === 0 ? "" : i === items.length - 1 ? " and " : ", "}
      {item}
    </Fragment>
  ));
}

const named = (players: readonly CardPlayerOut[]): ComponentChildren[] =>
  players.map((player) => <TapName key={player.playerId} player={player} />);

function got(side: ActivitySideOut, names: TeamNames): ComponentChildren {
  const picks = side.picks.map((pick) => {
    const whose = pick.fromTeam === side.team ? "" : ` (${teamLabel(names, pick.fromTeam)}'s)`;
    return `a ${pick.season} ${ordinal(pick.round)}-round pick${whose}`;
  });
  const money = side.money > 0 ? [`$${side.money}`] : [];
  const all = [...named(side.gets), ...picks, ...money];
  return all.length === 0 ? "Got nothing" : <>Got {together(all)}</>;
}

/** "Added X, dropped Y", and who did it where that wasn't the manager. */
function changed(move: ActivityOut, side: ActivitySideOut): ComponentChildren {
  const added = side.gets.length > 0;
  return (
    <>
      {added && <>Added {together(named(side.gets))}</>}
      {side.gives.length > 0 && (
        <>
          {added ? ", dropped " : "Dropped "}
          {together(named(side.gives))}
        </>
      )}
      {move.kind === "commissioner" && " by the commissioner"}
    </>
  );
}

function Move(props: {
  readonly move: ActivityOut;
  readonly names: TeamNames;
  readonly fresh: boolean;
  /** Its day, on the first move of each day. */
  readonly heading: string | null;
}): JSX.Element {
  const { move, names, fresh, heading } = props;
  return (
    <li>
      {heading !== null && <h3 class="otl-lately-day">{heading}</h3>}
      <div class="otl-lately-row">
        <div class="otl-lately-sides">
          {move.sides.map((side, i) => (
            <div key={side.team} class="otl-lately-side">
              <TeamDisc team={side.team} name={teamLabel(names, side.team)} size="s" />
              <span class="otl-team-words">
                <strong class="otl-team-name">
                  {teamLabel(names, side.team)}
                  {fresh && i === 0 && (
                    <>
                      <span class="otl-new" aria-hidden="true" />
                      <span class="otl-sr"> new</span>
                    </>
                  )}
                </strong>
                <span class="otl-team-sub">
                  {move.kind === "trade" ? got(side, names) : changed(move, side)}
                </span>
              </span>
            </div>
          ))}
        </div>
        {move.paid !== null && (
          <Figure tone="flat">
            <span class="otl-sr">paid </span>${move.paid}
          </Figure>
        )}
      </div>
    </li>
  );
}

/** One list, the day's heading inside its first row, so that "Show all" can take the
 * person to the first added row. */
function Days(props: {
  readonly moves: readonly ActivityOut[];
  readonly names: TeamNames;
  readonly now: number;
  readonly fresh: ReadonlySet<string>;
}): JSX.Element {
  const headings = props.moves.map((move) => dayHeading(move, props.now));
  return (
    <ol class="otl-lately-list">
      {props.moves.map((move, i) => (
        <Move
          key={signature(move)}
          move={move}
          names={props.names}
          fresh={props.fresh.has(signature(move))}
          heading={headings[i] === headings[i - 1] ? null : (headings[i] ?? null)}
        />
      ))}
    </ol>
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
      {props.platform === "espn" && (
        <p class="otl-note">
          ESPN gives no times for moves, so they're listed by week, once the week is over.
        </p>
      )}
      <div class="otl-lately-tabs" role="group" aria-label="Kind of move">
        {FILTERS.map((one) => (
          <button
            key={one.id}
            type="button"
            aria-pressed={one.id === filter}
            onClick={() => setFilter(one.id)}
          >
            {one.label}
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
}

interface Read {
  readonly loaded: LoadedActivity;
  readonly fresh: ReadonlySet<string>;
}

function useActivity(props: LatelyProps): { read: Read | null; again: () => void } {
  const { serverUrl, fetch, token, platform, leagueId, storage } = props;
  const [read, setRead] = useState<Read | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setRead(null);
    void loadActivity(fetch, serverUrl, token, platform, leagueId).then((loaded) => {
      if (!live) return;
      const key = `otc.lately.seen.${platform}.${leagueId}`;
      const fresh =
        loaded.kind === "ok" ? newSince(storage, key, loaded.activity.moves) : new Set<string>();
      setRead({ loaded, fresh });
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
