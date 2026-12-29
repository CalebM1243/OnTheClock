/**
 * "All players" (issue #2008), opened from Waivers: every player of the league to sort and
 * filter, with what each has scored in its scoring. A list of what happened, not advice: the
 * advice stays on Waivers. A row opens his player view. The choices hold for the visit.
 */
import type { JSX } from "preact";
import { useContext, useEffect, useState } from "preact/hooks";
import { OnlyPages } from "./limit";

import type { PlayerListOut, PlayerRowOut } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { Empty } from "../site/Empty";
import { Problem, ProblemRow } from "../site/Problem";
import { useAddedRows } from "../ui/added-rows";
import { PlayerMeta } from "../ui/PlayerMeta";
import type { Asking } from "./find-player";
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

function Who(props: { readonly row: PlayerRowOut; readonly games?: boolean }): JSX.Element {
  const { row } = props;
  const played = row.games === 1 ? "in 1 game" : `in ${row.games} games`;
  return (
    <th role="rowheader" scope="row">
      <span class="otl-all-who ot-taps">
        <Tap player={row} />
        <span class="otl-all-name">
          <strong>{row.name}</strong>
          <PlayerMeta player={row} short notes={[holder(row), ...(props.games ? [played] : [])]} />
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
  readonly columns: readonly UseColumn[];
  readonly phone: ReadonlySet<UseSort>;
}): JSX.Element {
  const { row, phone } = props;
  return (
    <tr role="row">
      <Who row={row} games />
      {props.columns.map((column) => (
        <td
          key={column.sort}
          role="cell"
          class={phone.has(column.sort) ? "num" : "num otl-all-wide"}
          data-label={column.said ?? column.label}
        >
          {used(row, column)}
        </td>
      ))}
    </tr>
  );
}

function Row({ row, over }: { readonly row: PlayerRowOut; readonly over: boolean }): JSX.Element {
  return (
    <tr role="row">
      <Who row={row} />
      <td role="cell" class="num" data-label="Points">
        {points(row.points)}
      </td>
      <td role="cell" class="num" data-label="Per game">
        {points(row.perGame)}
      </td>
      <td role="cell" class="num otl-all-wide">
        {row.games}
      </td>
      {!over && (
        <>
          <td role="cell" class="num otl-all-wide">
            {points(row.expected)}
          </td>
          <td role="cell" class="num otl-all-wide">
            {row.bye ?? "–"}
          </td>
        </>
      )}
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
        {props.rows.map((row) => (
          <UseRow key={row.playerId} row={row} columns={columns} phone={phone} />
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
  return (
    <table role="table" class="otl-all">
      <caption class="ot-sr">All players</caption>
      <thead role="rowgroup">
        <tr role="row">
          <Heading sort={sort} by="name" label="Player" onSort={onSort} />
          <Heading sort={sort} by="points" label="Points" onSort={onSort} />
          <Heading sort={sort} by="per_game" label="Per game" onSort={onSort} />
          <th role="columnheader" scope="col" class="otl-all-wide">
            Games
          </th>
          {!props.over && (
            <>
              <Heading sort={sort} by="ahead" label="This week" onSort={onSort} wide />
              <th role="columnheader" scope="col" class="otl-all-wide">
                Bye
              </th>
            </>
          )}
        </tr>
      </thead>
      <tbody role="rowgroup">
        {props.rows.map((row) => (
          <Row key={row.playerId} row={row} over={props.over} />
        ))}
      </tbody>
    </table>
  );
}

/** What the figures are, and what couldn't be listed. */
function lead(answer: PlayerListOut, show: Choices["show"]): string {
  const last = answer.weeks === answer.firstWeek;
  const span = last ? `week ${answer.weeks}` : `weeks ${answer.firstWeek} to ${answer.weeks}`;
  const scored =
    show === "use"
      ? `What each player was given to do in ${span}. This is what happened, not who to add.`
      : `Points scored in ${span}, in your league's scoring. This is what happened, not who to add.`;
  const what = answer.scored
    ? scored
    : "This season's scores can't be read right now, so no points are shown.";
  const count = answer.hidden;
  const left =
    count === 0
      ? ""
      : ` ${count} ${count === 1 ? "player is" : "players are"} left out: we can't tell who they are.`;
  return `${what}${left}`;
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
  return (
    <>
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
      <div class="otl-all-tabs" role="group" aria-label="Period">
        {PERIODS.filter(({ over }) => !props.over || over === "season").map(({ over, label }) => (
          <button
            key={over}
            type="button"
            aria-pressed={props.over || over === choices.over}
            onClick={() => onChange({ ...choices, over })}
          >
            {label}
          </button>
        ))}
      </div>
      {uses && hasUse(choices.position) && (
        <div class="otl-all-tabs" role="group" aria-label="Show">
          {(["points", "use"] as const).map((show) => (
            <button
              key={show}
              type="button"
              aria-pressed={show === choices.show}
              onClick={() => onChange({ ...choices, show })}
            >
              {show === "use" ? "Use" : "Points"}
            </button>
          ))}
        </div>
      )}
      <label class="otl-all-free">
        <input
          type="checkbox"
          checked={choices.freeOnly}
          onChange={(e) => onChange({ ...choices, freeOnly: e.currentTarget.checked })}
        />{" "}
        Free players only
      </label>
    </>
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
      {last === undefined && trouble === null && <p class="otl-note">Reading the players…</p>}
      {last !== undefined && (
        <>
          <p class="otl-note">{lead(last, choices.show)}</p>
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
    </div>
  );
}

function List(props: Asking): JSX.Element {
  const id = `${props.platform}:${props.leagueId}`;
  const [choices, setChoices] = useState(() => chosenBefore.get(id) ?? FIRST_CHOICES);
  const change = (next: Choices): void => {
    const whole = settled(next);
    chosenBefore.set(id, whole);
    setChoices(whole);
  };
  const state = usePages(props, choices);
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
      <Results state={state} choices={choices} onSort={(sort) => change({ ...choices, sort })} />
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
      />
    </PicturesFrom>
  );
}

export const playersTab: LeagueTab = {
  ...meta("players"),
  panel: (props) => <PlayersPage {...props} />,
};
