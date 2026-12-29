/**
 * "All players" (issue #2008), opened from Waivers: every player of the league to sort and
 * filter, with what each has scored in its scoring. A list of what happened, not advice: the
 * advice stays on Waivers. A row opens his player view. The choices hold for the visit.
 */
import type { JSX } from "preact";
import { useContext, useEffect, useRef, useState } from "preact/hooks";
import { OnlyPages } from "./limit";

import type { PlayerListOut, PlayerRowOut } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { Empty } from "../site/Empty";
import { Problem, ProblemRow } from "../site/Problem";
import { useAddedRows } from "../ui/added-rows";
import { PlayerMeta } from "../ui/PlayerMeta";
import { teamLetters } from "../site/TeamDisc";
import type { Asking } from "./find-player";
import { DefensesFor, meetsOf } from "./Meets";
import { chosenLeague } from "./load";
import { NoLeague, useChosenLeague } from "./Moves";
import { PicturesFrom } from "./pics";
import {
  loadList,
  type Choices,
  type ListPosition,
  type ListRead,
  type ListSort,
  type Over,
  type UseSort,
} from "./players-load";
import { meta } from "./more-meta";
import type { LeagueTab, TabProps } from "./types";
import { hasUse, onPhone, settled, useColumns, type UseColumn } from "./use-columns";
import { Loading } from "./Loading";

const POSITIONS: readonly (ListPosition | null)[] = [null, "QB", "RB", "WR", "TE", "K", "DEF"];
const PERIODS: readonly { readonly over: Over; readonly label: string }[] = [
  { over: "4", label: "Last 4 weeks" },
  { over: "1", label: "Last week" },
  { over: "season", label: "Season" },
];

/** By league, what was last chosen on this visit. */
const chosenBefore = new Map<string, Choices>();
const FIRST_CHOICES: Choices = {
  position: null,
  freeOnly: false,
  over: "4",
  sort: "points",
  show: "points",
};

/** Forgets the choices of this visit (tests start clean). */
export function forgetChoices(): void {
  chosenBefore.clear();
}

/** The pages read so far for one set of choices. */
interface Pages {
  readonly asked: string;
  readonly answers: readonly PlayerListOut[];
  /** The last read that didn't give a page, if it didn't. */
  readonly trouble: Exclude<ListRead, { kind: "ok" }> | null;
}

function usePages(asking: Asking, choices: Choices) {
  const asked = JSON.stringify(choices);
  const [pages, setPages] = useState<Pages>({ asked: "", answers: [], trouble: null });
  const [wanted, setWanted] = useState({ asked, page: 1, attempt: 0 });
  // Other choices start again at the first page.
  const page = wanted.asked === asked ? wanted.page : 1;
  useEffect(() => {
    let live = true;
    void loadList(asking, choices, page).then((read) => {
      if (!live) return;
      setPages((before) => {
        const kept = before.asked === asked ? before.answers.slice(0, page - 1) : [];
        return read.kind === "ok"
          ? { asked, answers: [...kept, read.answer], trouble: null }
          : { asked, answers: kept, trouble: read };
      });
    });
    return () => {
      live = false;
    };
    // The league is the page's `key`: another league is another page.
  }, [asked, page, wanted.attempt]);
  const current = pages.asked === asked;
  return {
    pages,
    /** The rows shown are for other choices, or the next page is on its way. */
    reading: !current || (pages.trouble === null && pages.answers.length < page),
    more: () => setWanted({ asked, page: page + 1, attempt: 0 }),
    again: () => {
      setPages((before) => ({ ...before, trouble: null }));
      setWanted({ asked, page, attempt: wanted.attempt + 1 });
    },
  };
}

/** Who has him, in the Waivers page's words for a free player who can't just be added. */
export function holder(row: PlayerRowOut): string {
  if (row.status === "yours") return "Yours";
  if (row.status === "taken") return row.owner ?? "Taken";
  if (row.addable === "claim") return "On waivers";
  return row.addable === "no" ? "Can't add today" : "Free";
}

const points = (value: number | null): string => (value === null ? "–" : value.toFixed(1));

/** Who has him as a mark, so a free player stands out from a rostered one. */
function Holder({ row }: { readonly row: PlayerRowOut }): JSX.Element {
  const said = holder(row);
  if (row.status === "taken") {
    return (
      <span class="otl-all-owner">
        <span class="otl-all-badge" data-letters={teamLetters(said)} aria-hidden="true" />
        {said}
      </span>
    );
  }
  const mark = row.status === "yours" ? "otl-all-yours" : said === "Free" && "otl-all-is-free";
  return mark === false ? <span>{said}</span> : <span class={mark}>{said}</span>;
}

/** Every tenth place is numbered. */
const tenth = (place: number): string => (place % 10 === 0 ? String(place) : "");

function Who(props: {
  readonly row: PlayerRowOut;
  /** Where he stands in the list, from 1. */
  readonly place: number;
  readonly games?: boolean;
}): JSX.Element {
  const { row } = props;
  const played = row.games === 1 ? "in 1 game" : `in ${row.games} games`;
  return (
    <th role="rowheader" scope="row">
      <span class="otl-all-who ot-taps">
        <span class="otl-all-place" aria-hidden="true" data-place={tenth(props.place)} />
        <Tap player={row} />
        <span class="otl-all-name">
          <strong>{row.name}</strong>
          <PlayerMeta
            player={row}
            meets={meetsOf(row)}
            short
            notes={[<Holder key="holder" row={row} />, ...(props.games ? [played] : [])]}
          />
        </span>
      </span>
    </th>
  );
}

/** A count, a share of snaps as a percentage, or a dash where the stats don't say. */
function used(row: PlayerRowOut, column: UseColumn): string {
  const value = row.use?.[column.key] ?? null;
  if (value === null) return "–";
  return column.key === "snaps" ? `${value}%` : `${value}`;
}

function UseRow(props: {
  readonly row: PlayerRowOut;
  readonly place: number;
  readonly columns: readonly UseColumn[];
  readonly phone: ReadonlySet<UseSort>;
  readonly sort: ListSort;
}): JSX.Element {
  const { row, phone } = props;
  return (
    <tr role="row">
      <Who row={row} place={props.place} games />
      {props.columns.map((column) => (
        <td
          key={column.sort}
          role="cell"
          class={cell(!phone.has(column.sort), column.sort === props.sort)}
          data-label={column.said ?? column.label}
        >
          {used(row, column)}
        </td>
      ))}
    </tr>
  );
}

const cell = (wide: boolean, by: boolean): string =>
  `num${wide ? " otl-all-wide" : ""}${by ? " otl-all-by" : ""}`;

type Figure = "points" | "per_game" | "games" | "ahead" | "bye";

interface FigureColumn {
  readonly key: Figure;
  readonly label: string;
  readonly of: (row: PlayerRowOut) => number | null;
  readonly said: (row: PlayerRowOut) => string | number;
  /** Only from 600 px, unless the list is sorted by it. */
  readonly wide: boolean;
  /** Its heading sorts by it. */
  readonly sorts?: ListSort;
}

const FIGURES: readonly FigureColumn[] = [
  {
    key: "points",
    label: "Points",
    of: (row) => row.points,
    said: (row) => points(row.points),
    wide: false,
    sorts: "points",
  },
  {
    key: "per_game",
    label: "Per game",
    of: (row) => row.perGame,
    said: (row) => points(row.perGame),
    wide: false,
    sorts: "per_game",
  },
  {
    key: "games",
    label: "Games",
    of: (row) => (row.games > 0 ? row.games : null),
    said: (row) => row.games,
    wide: true,
  },
  {
    key: "ahead",
    label: "This week",
    of: (row) => row.expected,
    said: (row) => points(row.expected),
    wide: true,
    sorts: "ahead",
  },
  {
    key: "bye",
    label: "Bye",
    of: (row) => row.bye,
    said: (row) => row.bye ?? "–",
    wide: true,
  },
];

/** The columns worth showing: none that holds only dashes, unless the list is sorted by it,
 * and none about a week ahead when the season is finished. */
function figures(
  rows: readonly PlayerRowOut[],
  over: boolean,
  sort: ListSort,
): readonly FigureColumn[] {
  return FIGURES.filter(
    (column) =>
      !(over && (column.key === "ahead" || column.key === "bye")) &&
      (column.sorts === sort || rows.some((row) => column.of(row) !== null)),
  );
}

function Row(props: {
  readonly row: PlayerRowOut;
  readonly place: number;
  readonly columns: readonly FigureColumn[];
  readonly sort: ListSort;
}): JSX.Element {
  const { row, sort } = props;
  return (
    <tr role="row">
      <Who row={row} place={props.place} />
      {props.columns.map((column) => (
        <td
          key={column.key}
          role="cell"
          class={cell(column.wide && column.sorts !== sort, column.sorts === sort)}
          data-label={column.label}
        >
          {column.said(row)}
        </td>
      ))}
    </tr>
  );
}

/** A column's heading that sorts by it; the sorted one says so. */
function Heading(props: {
  readonly sort: ListSort;
  readonly by: ListSort;
  readonly label: string;
  /** Said in place of a shortened label. */
  readonly said?: string | undefined;
  readonly onSort: (sort: ListSort) => void;
  readonly wide?: boolean;
}): JSX.Element {
  const sorted = props.sort === props.by;
  return (
    <th
      role="columnheader"
      scope="col"
      class={props.wide === true ? "otl-all-wide" : undefined}
      aria-sort={sorted ? (props.by === "name" ? "ascending" : "descending") : undefined}
    >
      <button type="button" onClick={() => props.onSort(props.by)}>
        {props.said === undefined ? (
          props.label
        ) : (
          <>
            <span aria-hidden="true">{props.label}</span>
            <span class="ot-sr">{props.said}</span>
          </>
        )}
      </button>
    </th>
  );
}

function UseTable(props: {
  readonly rows: readonly PlayerRowOut[];
  readonly choices: Choices;
  readonly onSort: (sort: ListSort) => void;
}): JSX.Element {
  const { onSort } = props;
  const { sort, position } = props.choices;
  const columns = useColumns(position);
  const phone = onPhone(columns, sort);
  return (
    <table role="table" class="otl-all otl-all-use">
      <caption class="ot-sr">All players, what each was given to do</caption>
      <thead role="rowgroup">
        <tr role="row">
          <Heading sort={sort} by="name" label="Player" onSort={onSort} />
          {columns.map((column) => (
            <Heading
              key={column.sort}
              sort={sort}
              by={column.sort}
              label={column.label}
              said={column.said}
              onSort={onSort}
              wide={!phone.has(column.sort)}
            />
          ))}
        </tr>
      </thead>
      <tbody role="rowgroup">
        {props.rows.map((row, i) => (
          <UseRow
            key={row.playerId}
            row={row}
            place={i + 1}
            columns={columns}
            phone={phone}
            sort={sort}
          />
        ))}
      </tbody>
    </table>
  );
}

function Table(props: {
  readonly rows: readonly PlayerRowOut[];
  /** A finished season has no week ahead: no "This week", no bye. */
  readonly over: boolean;
  readonly sort: ListSort;
  readonly onSort: (sort: ListSort) => void;
}): JSX.Element {
  const { sort, onSort } = props;
  const columns = figures(props.rows, props.over, sort);
  return (
    <table role="table" class="otl-all">
      <caption class="ot-sr">All players</caption>
      <thead role="rowgroup">
        <tr role="row">
          <Heading sort={sort} by="name" label="Player" onSort={onSort} />
          {columns.map((column) =>
            column.sorts === undefined ? (
              <th key={column.key} role="columnheader" scope="col" class="otl-all-wide">
                {column.label}
              </th>
            ) : (
              <Heading
                key={column.key}
                sort={sort}
                by={column.sorts}
                label={column.label}
                onSort={onSort}
                wide={column.wide && column.sorts !== sort}
              />
            ),
          )}
        </tr>
      </thead>
      <tbody role="rowgroup">
        {props.rows.map((row, i) => (
          <Row key={row.playerId} row={row} place={i + 1} columns={columns} sort={sort} />
        ))}
      </tbody>
    </table>
  );
}

const UNREAD = "Scores can't be read right now, so the list goes by this week's points.";

/** What stays on top: only that the scores couldn't be read. */
function warning(answer: PlayerListOut, sort: ListSort): string | null {
  if (answer.scored) return null;
  return sort === "ahead" ? UNREAD : "This season's scores can't be read right now.";
}

/** What the figures are, and what couldn't be listed: at the foot. */
function about(answer: PlayerListOut, show: Choices["show"]): string {
  const last = answer.weeks === answer.firstWeek;
  const span = last ? `week ${answer.weeks}` : `weeks ${answer.firstWeek} to ${answer.weeks}`;
  const what = !answer.scored
    ? ""
    : show === "use"
      ? `What each player was given to do in ${span}. This is what happened, not who to add.`
      : `Points scored in ${span}, in your league's scoring. This is what happened, not who to add.`;
  const count = answer.hidden;
  const left =
    count === 0
      ? ""
      : `${count} ${count === 1 ? "player is" : "players are"} left out: we can't tell who they are.`;
  return [what, left].filter((part) => part !== "").join(" ");
}

/** Tells the card how tall the choices are, for the column heads that stay under them. */
function barHeight(bar: HTMLDivElement | null): (() => void) | undefined {
  const card = bar?.parentElement;
  if (!bar || !card || typeof ResizeObserver === "undefined") return undefined;
  const watch = new ResizeObserver(() => {
    card.style.setProperty("--all-bar", `${bar.offsetHeight}px`);
  });
  watch.observe(bar);
  return () => watch.disconnect();
}

/** One of the two small menus. */
function Menu<T extends string>(props: {
  readonly name: string;
  readonly value: T;
  readonly options: readonly (readonly [T, string])[];
  readonly onPick: (value: T) => void;
}): JSX.Element {
  return (
    <select
      class="otl-all-menu"
      aria-label={props.name}
      value={props.value}
      onChange={(e) => props.onPick(e.currentTarget.value as T)}
    >
      {props.options.map(([value, label]) => (
        <option key={value} value={value}>
          {label}
        </option>
      ))}
    </select>
  );
}

function Filters(props: {
  readonly choices: Choices;
  /** A finished season is looked at whole. */
  readonly over: boolean;
  readonly onChange: (next: Choices) => void;
}): JSX.Element {
  const { choices, onChange } = props;
  // The sample league (limit.ts) has no record of what players were given to do.
  const uses = useContext(OnlyPages) === null;
  const periods = PERIODS.filter(({ over }) => !props.over || over === "season");
  const bar = useRef<HTMLDivElement>(null);
  useEffect(() => barHeight(bar.current), []);
  return (
    <div class="otl-all-bar" ref={bar}>
      <div class="otl-all-tabs" role="group" aria-label="Position">
        {POSITIONS.map((position) => (
          <button
            key={position ?? "All"}
            type="button"
            aria-pressed={position === choices.position}
            onClick={() => onChange({ ...choices, position })}
          >
            {position ?? "All"}
          </button>
        ))}
      </div>
      <div class="otl-all-views">
        <Menu
          name="Period"
          value={props.over ? "season" : choices.over}
          options={periods.map(({ over, label }) => [over, label] as const)}
          onPick={(over) => onChange({ ...choices, over })}
        />
        {uses && hasUse(choices.position) && (
          <Menu
            name="Show"
            value={choices.show}
            options={[
              ["points", "Points"],
              ["use", "Use"],
            ]}
            onPick={(show) => onChange({ ...choices, show })}
          />
        )}
        <button
          type="button"
          class="otl-all-chip"
          aria-pressed={choices.freeOnly}
          onClick={() => onChange({ ...choices, freeOnly: !choices.freeOnly })}
        >
          Free only
        </button>
      </div>
    </div>
  );
}

const beforeWeekOne = (pages: Pages): boolean => {
  const first = pages.answers[0];
  return first !== undefined && first.weeks === 0 && first.scored;
};

/** The table of the view chosen. */
function Rows(props: {
  readonly rows: readonly PlayerRowOut[];
  readonly choices: Choices;
  readonly onSort: (sort: ListSort) => void;
  readonly over: boolean;
}): JSX.Element {
  const { rows, choices, onSort } = props;
  if (rows.length === 0) return <p>Nobody matches.</p>;
  return choices.show === "use" ? (
    <UseTable rows={rows} choices={choices} onSort={onSort} />
  ) : (
    <Table rows={rows} over={props.over} sort={choices.sort} onSort={onSort} />
  );
}

/** Under the filters: the table, or why there is none. */
function Results(props: {
  readonly state: ReturnType<typeof usePages>;
  readonly choices: Choices;
  readonly onSort: (sort: ListSort) => void;
}): JSX.Element {
  const { choices } = props;
  const { pages, reading, more, again } = props.state;
  const { answers, trouble } = pages;
  const last = answers[answers.length - 1];
  const rows = answers.flatMap((answer) => answer.players);
  const goToAdded = useAddedRows(rows.length);
  return (
    <div aria-live="polite" aria-busy={reading}>
      {last === undefined && trouble === null && (
        <Loading shape="rows">Reading the players…</Loading>
      )}
      {last !== undefined && (
        <>
          {warning(last, choices.sort) !== null && (
            <p class="otl-note">{warning(last, choices.sort)}</p>
          )}
          <Rows
            rows={rows}
            choices={choices}
            onSort={props.onSort}
            over={last.over !== undefined}
          />
        </>
      )}
      {trouble?.kind === "failed" && (
        <ProblemRow part="The players" message={trouble.message} onRetry={again} />
      )}
      {trouble?.kind === "closed" && <p>{trouble.message}</p>}
      {last?.more === true && trouble === null && (
        <button
          type="button"
          class="otl-refresh"
          disabled={reading}
          onClick={(e) => {
            goToAdded(e.currentTarget, rows.length);
            more();
          }}
        >
          Show more ({last.total - rows.length} left)
        </button>
      )}
      {last !== undefined && about(last, choices.show) !== "" && (
        <p class="otl-note">{about(last, choices.show)}</p>
      )}
    </div>
  );
}

/** The choices, and the order the list is read in. With the scores unread, an order by
 * points is only the alphabet, so this week's points stand in until the next choice. That
 * stand-in isn't stored: only what the person chose is. */
function useOrder(asking: Asking) {
  const id = `${asking.platform}:${asking.leagueId}`;
  const [choices, setChoices] = useState(() => chosenBefore.get(id) ?? FIRST_CHOICES);
  /** The choices that came back with no scores. */
  const [unread, setUnread] = useState("");
  const stands = unread === JSON.stringify(choices);
  const read: Choices = stands ? { ...choices, sort: "ahead" } : choices;
  const state = usePages(asking, read);
  const first = state.pages.asked === JSON.stringify(read) ? state.pages.answers[0] : undefined;
  const byPoints = choices.sort === "points" || choices.sort === "per_game";
  // A finished season has no week ahead; a sort chosen by hand is left alone.
  const fallBack = first?.scored === false && first.over === undefined && byPoints;
  useEffect(() => {
    if (fallBack && choices.picked !== true) setUnread(JSON.stringify(choices));
  }, [fallBack, choices]);
  const change = (next: Choices): void => {
    const whole = settled(next);
    chosenBefore.set(id, whole);
    setChoices(whole);
  };
  const sortBy = (sort: ListSort): void => change({ ...choices, sort, picked: true });
  return { choices, read, state, change, sortBy };
}

function List(
  props: Asking & { readonly onOpenTab?: ((id: string) => void) | undefined },
): JSX.Element {
  const { choices, read, state, change, sortBy } = useOrder(props);
  if (beforeWeekOne(state.pages)) {
    return (
      <Empty
        heading="No games played yet"
        headingId="otl-all-none"
        action={{ label: "Open the Board", href: "/app/board/" }}
      >
        This list sorts players by what they have scored. Until week 1 is over, the Board ranks
        them.
      </Empty>
    );
  }
  return (
    <section class="ots-card otl-all-card" aria-labelledby="otl-all-title">
      {/* The page's title, or the row that leads back, says the name on screen. */}
      <h2 id="otl-all-title" class="ot-sr" data-page-heading>
        All players
      </h2>
      <Filters
        choices={choices}
        onChange={change}
        over={state.pages.answers[0]?.over !== undefined}
      />
      <DefensesFor
        league={props}
        week={state.pages.answers[0]?.week ?? 0}
        onOpenTab={props.onOpenTab}
      >
        <Results state={state} choices={read} onSort={sortBy} />
      </DefensesFor>
      <p class="otl-note">
        <a
          href="/app/steady/"
          style={{ display: "inline-flex", alignItems: "center", minHeight: "40px" }}
        >
          Who is steady and who goes up and down
        </a>
      </p>
    </section>
  );
}

function PlayersPage(props: TabProps): JSX.Element {
  const chosen = useChosenLeague(props);
  if (props.platform === "yahoo") {
    return (
      <Empty heading="Not for Yahoo leagues yet" headingId="otl-all-yahoo">
        Yahoo doesn't give us its list of players.
      </Empty>
    );
  }
  if (typeof chosen !== "string") return <NoLeague {...props} leagueId={chosen} />;
  const { platform, storage, serverUrl, fetch, token } = props;
  const username = chosenLeague(storage, platform)?.username ?? null;
  if (platform === "sleeper" && username === null) {
    return <Problem page what="your league" message="Choose your league again." />;
  }
  return (
    <PicturesFrom platform={platform}>
      <List
        key={`${platform}:${chosen}`}
        fetch={fetch}
        serverUrl={serverUrl}
        token={token}
        platform={platform}
        leagueId={chosen}
        username={username}
        onOpenTab={props.onOpenTab}
      />
    </PicturesFrom>
  );
}

export const playersTab: LeagueTab = {
  ...meta("players"),
  panel: (props) => <PlayersPage {...props} />,
};
