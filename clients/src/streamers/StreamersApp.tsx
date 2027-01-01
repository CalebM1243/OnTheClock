/**
 * Defenses and kickers for the next four weeks (#2204): every club in one table, the best
 * this week first, darker where the points are higher, and who has each in your league.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { StreamerRow, StreamersAnswer } from "../core/api.gen";
import { loadRemembered, type TextStore } from "../dashboard/remembered";
import { ESPN_404, type Failure, type LeagueFetch } from "../league/load";
import { Stale } from "../league/Stale";
import { chosenEspnLeague } from "../league/espn-choice";
import { NoEspnLeague, UNREAD_HEADING } from "../league/NoEspnLeague";
import { Loading } from "../league/Loading";
import { LeagueLine } from "../site/LeagueLine";
import { Empty } from "../site/Empty";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SiteFooter } from "../ui/SiteNav";
import { holderWords, matchup, type Order, shadesOf, sorted, type Spot, whyNotFirst } from "./grid";
import { type Loaded, loadStreamers, streamersPath } from "./load";
import { ClubLogo } from "../teams/ClubLogo";
import { MoreRight } from "../site/MoreRight";
import { WHY_STREAMERS } from "../site/why-differ";

export interface StreamersAppProps {
  /** The page\'s own query. */
  readonly search?: string;
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
}

const SPOTS: readonly (readonly [Spot, string])[] = [
  ["DEF", "Defenses"],
  ["K", "Kickers"],
];

function useGrid(props: StreamersAppProps, spot: Spot, attempt: number): Loaded | null {
  const { fetch, serverUrl, storage } = props;
  const [token] = useState(() => loadRemembered(storage).token);
  const [read, setRead] = useState<{ spot: Spot; loaded: Loaded } | null>(null);
  useEffect(() => {
    let live = true;
    setRead(null);
    void loadStreamers(fetch, serverUrl, token, streamersPath(storage, spot)).then((loaded) => {
      if (live) setRead({ spot, loaded });
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, spot, attempt]);
  // The other position's grid is never shown under this one's name.
  return read?.spot === spot ? read.loaded : null;
}

/** The positions the league starts, as last read; a grid it doesn't start is left for
 * the one it does. */
function useSpots(loaded: Loaded | null, spot: Spot, setSpot: (spot: Spot) => void) {
  const [spots, setSpots] = useState<readonly Spot[]>(["DEF", "K"]);
  const read = loaded?.kind === "ok" ? loaded.answer.spots : null;
  useEffect(() => {
    if (read === null) return;
    setSpots(read);
    const [other] = read;
    if (other !== undefined && !read.includes(spot)) setSpot(other);
  }, [read, spot]);
  return spots;
}

/** The position the address names (`?position=K`), defenses otherwise. */
const askedSpot = (search: string | undefined): Spot =>
  new URLSearchParams(search).get("position") === "K" ? "K" : "DEF";

export function StreamersApp(props: StreamersAppProps): JSX.Element {
  const [spot, setSpot] = useState<Spot>(() => askedSpot(props.search));
  const [attempt, setAttempt] = useState(0);
  const loaded = useGrid(props, spot, attempt);
  const spots = useSpots(loaded, spot, setSpot);
  return (
    <div class="ots-frame">
      <PageHeader
        page={null}
        back
        heading="Defenses and kickers"
        help="streamers"
        line="Four weeks at once, so you can pick up one that is good now and next week."
      />
      <LeagueLine storage={props.storage} />
      <div class="ots-page">
        {spots.length > 1 && (
          <div class="ot-seg" role="group" aria-label="Position">
            {SPOTS.filter(([id]) => spots.includes(id)).map(([id, label]) => (
              <button key={id} type="button" aria-pressed={spot === id} onClick={() => setSpot(id)}>
                {label}
              </button>
            ))}
          </div>
        )}
        {spot === "K" && (
          <p class="ost-note">Our own test found no gain from swapping kickers each week.</p>
        )}
        <Body
          loaded={loaded}
          spot={spot}
          who={{ storage: props.storage, token: loadRemembered(props.storage).token }}
          onRetry={() => setAttempt((n) => n + 1)}
        />
      </div>
      <SiteFooter />
    </div>
  );
}

interface BodyProps {
  readonly loaded: Loaded | null;
  readonly spot: Spot;
  readonly onRetry: () => void;
  /** Whose phone this is, for the card of a league not read yet. */
  readonly who: { readonly storage: TextStore; readonly token: string };
}

/** The league's read is missing, has run out, or failed. */
function NoGrid(
  props: Pick<BodyProps, "who" | "onRetry"> & { readonly loaded: Failure },
): JSX.Element {
  const { loaded, who, onRetry } = props;
  if (loaded.kind === "problem" && loaded.message === ESPN_404) {
    return <NoEspnLeague {...who} heading={UNREAD_HEADING} onRetry={onRetry} />;
  }
  if (loaded.kind === "stale") {
    const leagueId = chosenEspnLeague(who.storage);
    return <Stale message={loaded.message} leagueId={leagueId} onAgain={onRetry} />;
  }
  const message = loaded.kind === "problem" ? loaded.message : "Couldn't read the grid.";
  return <Problem page what="the grid" message={message} onRetry={onRetry} />;
}

function Body(props: BodyProps): JSX.Element {
  const { loaded } = props;
  if (loaded === null) return <Loading shape="card">Reading the next four weeks…</Loading>;
  if (loaded.kind === "needs-key") {
    return (
      <Empty heading="Sign in first" action={{ label: "Open League", href: "../league/" }}>
        Sign in on the League page.
      </Empty>
    );
  }
  if (loaded.kind === "closed") {
    return (
      <Empty heading="Nothing to pick up now" action={{ label: "Open League", href: "../league/" }}>
        {loaded.message}
      </Empty>
    );
  }
  if (loaded.kind !== "ok") return <NoGrid {...props} loaded={loaded} />;
  const { answer } = loaded;
  if (answer.spots.length === 0) {
    return (
      <Empty
        heading="Nothing to pick up here"
        action={{ label: "Open League", href: "../league/" }}
      >
        Your league starts no defense and no kicker.
      </Empty>
    );
  }
  // On the way to the grid the league does start.
  if (!answer.spots.includes(props.spot)) return <Loading shape="card">Reading…</Loading>;
  if (answer.week === null || answer.rows.length === 0) {
    return (
      <Empty heading="No games to show" action={{ label: "Open League", href: "../league/" }}>
        The grid fills once the season's first week is near.
      </Empty>
    );
  }
  if (props.spot === "K" && answer.scoring === "league" && paysNothing(answer.rows)) {
    return (
      <Empty
        heading="Your league has no points for kickers"
        action={{ label: "Open League", href: "../league/" }}
      >
        Any kicker will do.
      </Empty>
    );
  }
  return <Grid answer={answer} spot={props.spot} />;
}

/** Every projected number is nothing: the league's rules pay a kicker for nothing. */
function paysNothing(rows: readonly StreamerRow[]): boolean {
  const points = rows.flatMap((row) => row.cells.flatMap((cell) => cell.points ?? []));
  return points.length > 0 && points.every((n) => Math.abs(n) < 0.05);
}

/** What the numbers are, under the table. */
function About({ answer, spot }: { readonly answer: StreamersAnswer; readonly spot: Spot }) {
  return (
    <>
      <p class="ost-note">
        {spot === "DEF" ? "This week comes from the betting line, as on Waivers. " : ""}
        Later weeks are Sleeper's projections and are rough. {WHY_STREAMERS}
      </p>
      <p class="ost-note">
        {answer.scoring === "league"
          ? "Projections use your league's scoring."
          : "Projections use standard scoring."}
      </p>
      {!answer.projectionsRead && (
        <p class="ost-note">Some of Sleeper's projections couldn't be read just now.</p>
      )}
    </>
  );
}

function Sort(props: {
  readonly order: Order;
  readonly two: boolean;
  readonly onOrder: (order: Order) => void;
}): JSX.Element | null {
  if (!props.two) return null;
  return (
    <button
      type="button"
      class="ot-btn ost-two"
      aria-pressed={props.order === "two"}
      onClick={() => props.onOrder(props.order === "two" ? 0 : "two")}
    >
      Best two weeks together
    </button>
  );
}

/** What the table holds and how it is ordered; a week of null is two weeks together. */
function sortedBy(count: number, spot: Spot, week: number | null): string {
  const what = spot === "DEF" ? "defenses" : "kickers";
  return `${count} ${what}, ${week === null ? "best two weeks together" : `best in week ${week} first`}`;
}

function Grid({ answer, spot }: { readonly answer: StreamersAnswer; readonly spot: Spot }) {
  const [order, setOrder] = useState<Order>(0);
  const rows = sorted(answer.rows, order);
  const shade = shadesOf(answer.rows);
  const why = spot === "DEF" ? whyNotFirst(answer.rows) : null;
  return (
    <>
      {why !== null && <p class="ost-why">{why}</p>}
      <Sort order={order} two={answer.weeks.length > 1} onOrder={setOrder} />
      {/* A new order moves every row: a screen reader is told which it is now. */}
      <p class="ost-said" role="status">
        {sortedBy(rows.length, spot, order === "two" ? null : (answer.weeks[order] ?? null))}
      </p>
      <MoreRight scroll="ost-scroll" label="Weeks ahead">
        <table
          class="ost-grid"
          aria-label={spot === "DEF" ? "Defenses by week" : "Kickers by week"}
        >
          <thead>
            <tr>
              <th scope="col">{spot === "DEF" ? "Defense" : "Kicker"}</th>
              {answer.weeks.map((week, at) => (
                <th key={week} scope="col" aria-sort={order === at ? "descending" : undefined}>
                  <button type="button" onClick={() => setOrder(at)}>
                    Week {week}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <Line key={row.team} row={row} shade={shade} />
            ))}
          </tbody>
        </table>
      </MoreRight>
      <About answer={answer} spot={spot} />
    </>
  );
}

function Line(props: {
  readonly row: StreamerRow;
  readonly shade: (points: number | null) => number;
}): JSX.Element {
  const { row, shade } = props;
  const holder = holderWords(row);
  return (
    <tr data-holder={row.holder ?? undefined}>
      <th scope="row">
        <span class="ost-who">
          <ClubLogo code={row.team} />
          <span class="ost-words">
            <span class="ost-name ot-keep">{row.name}</span>
            {holder !== null && (
              <span class="ost-holder ot-cut" title={holder}>
                {holder}
              </span>
            )}
          </span>
        </span>
      </th>
      {row.cells.map((cell) => (
        <td key={cell.week} data-shade={shade(cell.points)}>
          <span class="ost-points">{cell.bye ? "Bye" : (cell.points?.toFixed(1) ?? "–")}</span>
          {!cell.bye && <span class="ost-vs">{matchup(cell)}</span>}
        </td>
      ))}
    </tr>
  );
}
