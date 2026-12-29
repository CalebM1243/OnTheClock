/** "Draft class" (/app/draft-class/): one year's quarterbacks, runners, receivers and tight
 * ends, what they measured, where they were picked, and earlier players built like them. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { DraftClass } from "../core/api.gen";
import { PlayerOpener } from "../player/Tap";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { Skeleton } from "../site/Skeleton";
import { SiteFooter } from "../ui/SiteNav";
import { loadClass, type ClassFetch, type Loaded } from "./load";
import { PlayerCard } from "./PlayerCard";
import { arranged, ORDERS, type Order } from "./sorting";
import { ClubLink } from "../site/ClubLink";
import { clubName, PLURALS, TESTS } from "./words";

export const CLASS_PAGE = "/app/draft-class/";
const POSITIONS = ["QB", "RB", "WR", "TE"] as const;

function useClass(fetchFn: ClassFetch, serverUrl: string, year: number | null, token: string) {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [asks, setAsks] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadClass(fetchFn, serverUrl, year, token).then((read) => {
      if (live) setLoaded(read);
    });
    return () => {
      live = false;
    };
  }, [fetchFn, serverUrl, year, token, asks]);
  return { loaded, retry: () => setAsks((n) => n + 1) };
}

function Choice<T extends string>(props: {
  readonly label: string;
  readonly value: T;
  readonly options: readonly (readonly [T, string])[];
  readonly onChange: (value: T) => void;
}): JSX.Element {
  return (
    <label class="odc-choice">
      <span>{props.label}</span>
      <select value={props.value} onChange={(e) => props.onChange(e.currentTarget.value as T)}>
        {props.options.map(([value, words]) => (
          <option key={value} value={value}>
            {words}
          </option>
        ))}
      </select>
    </label>
  );
}

function Players({ data, position, order }: { data: DraftClass; position: string; order: Order }) {
  const shown = data.players.filter((p) => p.position === position);
  if (shown.length === 0)
    return <p class="ots-card">No {PLURALS[position]} are in this class yet.</p>;
  return (
    <>
      {arranged(shown, order).map(([club, list]) => (
        <section key={club} class="odc-club" aria-label={club === "" ? "Players" : clubName(club)}>
          {club !== "" && (
            <h2>
              <ClubLink code={club}>{clubName(club)}</ClubLink>
            </h2>
          )}
          <ul class="odc-list">
            {list.map((player) => (
              <PlayerCard key={`${player.name} ${player.college}`} player={player} />
            ))}
          </ul>
        </section>
      ))}
    </>
  );
}

function Shown({ data, onYear }: { data: DraftClass; onYear: (year: number) => void }) {
  const [position, setPosition] = useState<string>("QB");
  const [order, setOrder] = useState("picked");
  if (data.year === null)
    return <p class="ots-card">The class isn&apos;t read yet. Try again in a few minutes.</p>;
  const drafted = data.players.some((p) => p.round !== null);
  const orders = ORDERS.filter(([key]) => drafted || (key !== "picked" && key !== "club"));
  return (
    <>
      <div class="odc-tabs" role="group" aria-label="Position">
        {POSITIONS.map((p) => (
          <button
            key={p}
            type="button"
            aria-pressed={p === position}
            onClick={() => setPosition(p)}
          >
            {p}
          </button>
        ))}
      </div>
      <div class="odc-choices">
        <Choice
          label="Year"
          value={String(data.year)}
          options={data.years.map((y) => [String(y), String(y)] as const)}
          onChange={(y) => onYear(Number(y))}
        />
        <Choice label="Order by" value={order} options={orders} onChange={setOrder} />
      </div>
      <Players data={data} position={position} order={drafted ? order : "name"} />
      <p class="odc-credit">
        Data from nflverse (CC BY 4.0). Players built like each are closest in height, weight and
        40-yard time among those from three or more years before. It is not a forecast, and they are
        not the best three. Times are combine times; {TESTS.forty?.name.toLowerCase()} and other
        tests a player skipped are left out, never counted as zero.
      </p>
    </>
  );
}

export function DraftClassApp(props: {
  readonly serverUrl: string;
  readonly fetch: ClassFetch;
  /** The access key this browser remembers, if it uses one. */
  readonly token?: string;
}): JSX.Element {
  const [year, setYear] = useState<number | null>(null);
  const { loaded, retry } = useClass(props.fetch, props.serverUrl, year, props.token ?? "");
  const read = loaded !== null && "data" in loaded ? loaded.data : null;
  return (
    <div class="ots-frame">
      <PageHeader
        page={null}
        help="draftclass"
        heading="Draft class"
        line={`Combine numbers and draft places${read?.year ? `, ${read.year}` : ""}.`}
      />
      <div class="ots-page">
        {loaded === null && <Skeleton shape="rows" />}
        {loaded !== null && "failed" in loaded && (
          <Problem page what="the draft class" message={loaded.failed} onRetry={retry} />
        )}
        {read !== null && (
          <PlayerOpener platform="sleeper">
            <Shown data={read} onYear={setYear} />
          </PlayerOpener>
        )}
      </div>
      <SiteFooter current={CLASS_PAGE} />
    </div>
  );
}
