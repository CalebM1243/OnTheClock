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
import { ALL_ORDERS, arranged, byRound, ORDERS, type Order } from "./sorting";
import { ClubLink } from "../site/ClubLink";
import { clubName, PLURALS } from "./words";

export const CLASS_PAGE = "/app/draft-class/";
const POSITIONS = ["QB", "RB", "WR", "TE"] as const;
const ALL = "All";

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

/** The groups to draw, each with its heading: rounds for the whole class in draft order,
 * clubs when ordered by club, else one group without a heading. */
function groups(shown: DraftClass["players"], everyone: boolean, order: Order) {
  if (everyone && order === "picked") {
    return byRound(shown).map(([title, list]) => ({ title, club: "", list }));
  }
  return arranged(shown, order).map(([club, list]) => ({ title: "", club, list }));
}

function Players({ data, position, order }: { data: DraftClass; position: string; order: Order }) {
  const everyone = position === ALL;
  const shown = data.players.filter((p) => everyone || p.position === position);
  if (shown.length === 0)
    return <p class="ots-card">No {PLURALS[position] ?? "players"} are in this class yet.</p>;
  return (
    <>
      {shown.some((p) => p.tests.length > 0) && (
        <p class="odc-note">Bars: how he compares with others at his position since 2000.</p>
      )}
      {groups(shown, everyone, order).map(({ title, club, list }) => (
        <section
          key={title || club}
          class="odc-club"
          aria-label={title || (club === "" ? "Players" : clubName(club))}
        >
          {title !== "" && <h2>{title}</h2>}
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

/** The order in use: the one chosen where it is offered, else the draft's own, or the name
 * before anyone is drafted. */
function inUse(chosen: Order, offered: readonly (readonly [Order, string])[]): Order {
  if (offered.some(([key]) => key === chosen)) return chosen;
  return offered[0]?.[0] ?? "name";
}

function Shown({ data, onYear }: { data: DraftClass; onYear: (year: number) => void }) {
  const [position, setPosition] = useState<string>(ALL);
  const [order, setOrder] = useState("picked");
  if (data.year === null)
    return (
      <p class="ots-card odc-unread">The class isn&apos;t read yet. Try again in a few minutes.</p>
    );
  const drafted = data.players.some((p) => p.round !== null);
  const orders = ORDERS.filter(
    ([key]) =>
      (drafted || (key !== "picked" && key !== "club")) &&
      (position !== ALL || ALL_ORDERS.has(key)),
  );
  const used = inUse(order, orders);
  return (
    <div class="odc-shown">
      <div class="odc-controls">
        <div class="odc-tabs" role="group" aria-label="Position">
          {[ALL, ...POSITIONS].map((p) => (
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
          <Choice label="Order by" value={used} options={orders} onChange={setOrder} />
        </div>
      </div>
      <Players data={data} position={position} order={used} />
      <p class="odc-credit">
        Data from nflverse (CC BY 4.0). Players built like each are closest in height, weight and
        40-yard time among those from three or more years before. Tests a player skipped are left
        out.
      </p>
    </div>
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
    <div class="ots-frame odc-page">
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
