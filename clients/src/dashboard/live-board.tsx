/**
 * The live draft page's Board tab and its "Just taken" line. The website only: the draft
 * room the extension sits on has a board of its own. The grid is loaded when the tab is
 * first opened.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { DraftPick, DraftSnapshot } from "../core/api.gen";
import { sincePicks, sinceWords, type Since, type UsualPicks } from "../core/since";
import { teamChoices } from "../core/view";
import { BoardButton } from "../share/BoardButton";
import { boardOf } from "../share/board-data";
import type { BoardView, PanelBoard } from "../ui/Panel";
import type { Guessing } from "./LikelyPicks";
import { PickStrip } from "./PickStrip";
import { SINCE_CSS, SinceList } from "./SinceList";

/** How many of the latest picks the line names. */
const TAKEN = 3;

/** "Just taken: Saquon Barkley (RB) · CeeDee Lamb (WR)", newest first. "" before the first
 * pick, and null when no draft is under way, or in an auction: its clock says the last sale. */
export function justTaken(snapshot: DraftSnapshot): string | null {
  if (snapshot.status !== "drafting" && snapshot.status !== "paused") return null;
  if (snapshot.context.settings.draftType === "auction") return null;
  const latest = snapshot.picks
    .filter((pick) => !pick.isKeeper)
    .sort((a, b) => b.pickNo - a.pickNo)
    .slice(0, TAKEN);
  if (latest.length === 0) return "";
  const one = (pick: DraftPick): string => `${pick.player.name} (${pick.player.position ?? "?"})`;
  return `Just taken: ${latest.map(one).join(" · ")}`;
}

type Grid = typeof import("./LiveGrid").LiveGrid;

function LazyGrid(props: {
  readonly snapshot: DraftSnapshot;
  readonly slot: number | null;
  readonly guessing?: Guessing | undefined;
}): JSX.Element {
  const [grid, setGrid] = useState<{ readonly Grid: Grid } | "failed" | null>(null);
  useEffect(() => {
    let live = true;
    import("./LiveGrid").then(
      (loaded) => {
        if (live) setGrid({ Grid: loaded.LiveGrid });
      },
      () => {
        if (live) setGrid("failed");
      },
    );
    return () => {
      live = false;
    };
  }, []);
  if (grid === null) return <p class="otc-empty">Opening the board…</p>;
  if (grid === "failed") {
    return <p class="otc-empty">The board didn't load. Reload the page to try again.</p>;
  }
  return <grid.Grid snapshot={props.snapshot} slot={props.slot} guessing={props.guessing} />;
}

const VIEWS: readonly { readonly id: BoardView; readonly label: (since: Since) => string }[] = [
  { id: "since", label: (since) => (since.sincePick ? "Since your pick" : "Picks so far") },
  { id: "grid", label: () => "Whole board" },
];

/** The two ways to read the board, as a radio group: one Tab stop, arrows move and choose. */
function ViewSwitch(props: {
  readonly since: Since;
  readonly view: BoardView;
  readonly onView: (view: BoardView) => void;
}): JSX.Element {
  const at = VIEWS.findIndex((view) => view.id === props.view);
  const onKeyDown = (event: KeyboardEvent): void => {
    const forward = event.key === "ArrowRight" || event.key === "ArrowDown";
    if (!forward && event.key !== "ArrowLeft" && event.key !== "ArrowUp") return;
    event.preventDefault();
    const to = (at + (forward ? 1 : VIEWS.length - 1)) % VIEWS.length;
    const next = VIEWS[to];
    if (next === undefined) return;
    props.onView(next.id);
    const group = event.currentTarget as HTMLElement | null;
    group?.querySelectorAll<HTMLElement>('[role="radio"]')[to]?.focus();
  };
  return (
    <div
      class="otc-seg otd-board-switch"
      role="radiogroup"
      aria-label="Board view"
      onKeyDown={onKeyDown}
    >
      {VIEWS.map((view) => {
        const on = view.id === props.view;
        return (
          <button
            type="button"
            role="radio"
            class="otc-seg-btn"
            key={view.id}
            aria-checked={on ? "true" : "false"}
            tabIndex={on ? 0 : -1}
            onClick={() => props.onView(view.id)}
          >
            {view.label(props.since)}
          </button>
        );
      })}
    </div>
  );
}

/** The grid, with the button for its picture over it once the draft is over. */
function Whole(props: {
  readonly snapshot: DraftSnapshot;
  readonly slot: number | null;
  readonly guessing?: Guessing | undefined;
}): JSX.Element {
  const { snapshot, slot, guessing } = props;
  const { teams, rounds, draftType } = snapshot.context.settings;
  const grid = <LazyGrid snapshot={snapshot} slot={slot} guessing={guessing} />;
  if (snapshot.status !== "complete") return grid;
  const auction = draftType === "auction";
  return (
    <>
      <BoardButton board={boardOf(snapshot.picks, { teams, rounds, auction, slot })} />
      {grid}
    </>
  );
}

/** The Board tab: the grid, and once the room has picked while the person waited, a choice
 * between the grid and the list of those picks. */
function BoardBody(props: {
  readonly snapshot: DraftSnapshot;
  readonly slot: number | null;
  readonly since: Since | null;
  readonly view: BoardView;
  readonly onView: (view: BoardView) => void;
  readonly onBig?: (() => void) | undefined;
  readonly guessing?: Guessing | undefined;
}): JSX.Element {
  const { since, guessing } = props;
  const grid = <Whole snapshot={props.snapshot} slot={props.slot} guessing={guessing} />;
  const big = props.onBig === undefined ? null : <BigButton onClick={props.onBig} />;
  if (since === null || since.picks.length === 0) {
    return (
      <>
        {big}
        {grid}
      </>
    );
  }
  return (
    <>
      <style>{SINCE_CSS}</style>
      {/* One row on a laptop: the choice of view, and the TV board at its end. */}
      <div class="otd-board-bar">
        <ViewSwitch since={since} view={props.view} onView={props.onView} />
        {big}
      </div>
      {props.view === "since" ? <SinceList since={since} /> : grid}
    </>
  );
}

/** The way to the TV board (BigScreen.tsx), on a screen wide enough to be joined to one. */
function BigButton(props: { readonly onClick: () => void }): JSX.Element {
  return (
    <>
      <style>{BIG_BUTTON_CSS}</style>
      <button type="button" class="otd-big-open" onClick={props.onClick}>
        Big screen
      </button>
    </>
  );
}

const BIG_BUTTON_CSS = `.otd-big-open { display: none; }
@media (min-width: 1024px) { .otc .otd-board-bar { display: flex; align-items: center; justify-content: space-between; } .otc .otd-board-bar .otd-board-switch { flex: 0 1 420px; } .otc .otd-board-bar .otd-big-open { align-self: center; } }
@media (min-width: 1024px) { .otc .otd-big-open { display: inline-flex; flex: none; align-self: flex-end; align-items: center; min-height: 36px; margin: 0 12px; padding: 0 14px; border: 1px solid var(--strong-line); border-radius: var(--ot-radius-md); background: var(--raised); font-weight: 600; } }`;

/** From this long a pick on, a bar of the time left would seem to stand still. */
const SLOW_SECONDS = 600;

const NO_USUAL: UsualPicks = new Map();

/** What the panel needs for its Board tab, from the draft as it stands. `usual` is every
 * usual pick the reports have named so far, for "12 picks early". */
export function liveBoard(
  snapshot: DraftSnapshot,
  slot: number | null,
  usual: UsualPicks = NO_USUAL,
  onBig?: () => void,
  guessing?: Guessing,
): PanelBoard {
  const mine = teamChoices(snapshot).some((team) => team.slot === slot) ? slot : null;
  const since = sincePicks(snapshot, mine, usual);
  const taken = justTaken(snapshot);
  const seconds = snapshot.context.settings.pickTimerSeconds;
  return {
    taken,
    since: sinceWords(since),
    strip: taken === null ? null : <PickStrip snapshot={snapshot} slot={mine} />,
    pickSeconds: seconds !== null && seconds > 0 && seconds <= SLOW_SECONDS ? seconds : null,
    wide: snapshot.context.settings.draftType !== "auction",
    body: (view, onView) => (
      <BoardBody {...{ snapshot, since, view, onView, onBig, guessing }} slot={mine} />
    ),
  };
}
