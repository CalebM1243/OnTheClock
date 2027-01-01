/**
 * The panel's Opponents tab: a row for each other team, its roster so far by position
 * first. Who picks for a team (the three-way switch) waits behind a button on its row.
 */
import { createContext, type ComponentType, type JSX } from "preact";
import { useContext, useLayoutEffect, useRef, useState } from "preact/hooks";

import type { Presence } from "../core/api.gen";
import { percent } from "../core/format";
import type { OpponentRow, OpponentsView, UpcomingView } from "../core/view";
import { Empty, Notes } from "./common";
import type { SayPresence } from "./Panel";
import { AsIf, beforeYou, laterTeams } from "./Rails";
import { CanBid, MoneyLeft } from "./AuctionFloor";
import { MateSaid } from "./mate-said";
import { LikelyChips, Roster } from "./words";

const PRESENCE_CHOICES: readonly {
  readonly value: Presence;
  readonly label: string;
  readonly title: string;
}[] = [
  { value: "auto", label: "Auto", title: "We judge from this team's picks" },
  { value: "autopick", label: "On autopick", title: "Sleeper or ESPN is picking for this team" },
  { value: "present", label: "Here", title: "This team's manager is picking in person" },
];

/** The row whose switch is open, and the word the person has just chosen in it. */
interface Open {
  readonly id: string;
  readonly asked: Presence | null;
}

/** The model's own guess, shown while the person has said nothing. */
export function likelyAutopick(row: OpponentRow): boolean {
  return row.presence === "auto" && row.autopick !== null && row.autopick >= 0.5;
}

/** Who makes this team's picks, as the person sees it: three buttons, one pressed. */
export function PresenceControl({
  row,
  busy,
  onChoose,
}: {
  readonly row: OpponentRow;
  /** A word on some team is on its way: every toggle waits for its answer. */
  readonly busy: boolean;
  readonly onChoose: (presence: Presence) => void;
}) {
  // One Tab stop for the group, and the arrow keys move and choose, as a radio group's do.
  // While an answer is awaited the buttons stay (aria-disabled, not disabled), so focus
  // is not dropped.
  const at = PRESENCE_CHOICES.findIndex((choice) => choice.value === row.presence);
  const choose = (index: number, group: HTMLElement | null): void => {
    const choice = PRESENCE_CHOICES[index];
    if (choice === undefined || busy) return;
    if (choice.value !== row.presence) onChoose(choice.value);
    group?.querySelectorAll<HTMLElement>('[role="radio"]')[index]?.focus();
  };
  const onKeyDown = (event: KeyboardEvent): void => {
    const count = PRESENCE_CHOICES.length;
    let to: number | null = null;
    if (event.key === "ArrowRight" || event.key === "ArrowDown") to = (at + 1) % count;
    else if (event.key === "ArrowLeft" || event.key === "ArrowUp") to = (at - 1 + count) % count;
    if (to === null) return;
    event.preventDefault();
    choose(to, event.currentTarget as HTMLElement | null);
  };
  return (
    <div
      class="otc-seg"
      role="radiogroup"
      aria-label={`Who picks for ${row.name}`}
      data-busy={row.saying ? "true" : "false"}
      onKeyDown={onKeyDown}
    >
      {PRESENCE_CHOICES.map((choice, index) => {
        const on = row.presence === choice.value;
        return (
          <button
            type="button"
            role="radio"
            class="otc-seg-btn"
            key={choice.value}
            aria-checked={on ? "true" : "false"}
            aria-disabled={busy ? "true" : undefined}
            tabIndex={on || (at < 0 && index === 0) ? 0 : -1}
            title={choice.title}
            onClick={() => {
              if (!busy) onChoose(choice.value);
            }}
          >
            {choice.label}
          </button>
        );
      })}
    </div>
  );
}

/** The button that opens the switch, its state as its words. */
function WhoButton(props: {
  readonly row: OpponentRow;
  readonly open: boolean;
  readonly onClick: () => void;
  readonly button: { current: HTMLButtonElement | null };
}) {
  const { row, open } = props;
  const likely = likelyAutopick(row);
  const chosen = PRESENCE_CHOICES.find((choice) => choice.value === row.presence);
  return (
    <button
      type="button"
      class="otc-opp-who"
      ref={props.button}
      aria-expanded={open ? "true" : "false"}
      title={likely ? `${percent(row.autopick ?? 0)} likely` : chosen?.title}
      onClick={props.onClick}
    >
      <span class="otc-sr">{`Who picks for ${row.name}: `}</span>
      <span>
        {likely ? "Likely autopick" : (chosen?.label ?? "Auto")}
        <svg
          width="10"
          height="10"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="3"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d={open ? "m18 15-6-6-6 6" : "m6 9 6 6 6-6"} />
        </svg>
      </span>
    </button>
  );
}

/** Puts focus back on the row's button, unless the person has since gone elsewhere (the
 * panel may sit in a shadow root beside a draft room's own fields). */
function refocus(button: HTMLElement | null, group: Element | null): void {
  if (button === null) return;
  const page = button.ownerDocument;
  const active = (button.getRootNode() as Document | ShadowRoot).activeElement;
  const inHere = active !== null && (group?.contains(active) === true || active === button);
  if (inHere || page.activeElement === page.body) button.focus({ preventScroll: true });
}

interface RowProps {
  readonly row: OpponentRow;
  /** This team's picks before the person's next turn, with who it will likely take. */
  readonly picks: readonly UpcomingView[];
  /** Likely picks as plain words, not chips: on the person's turn every team has them. */
  readonly brief: boolean;
  readonly busy: boolean;
  readonly onSay: SayPresence | null;
  /** Set while this row's switch is open. */
  readonly open: Open | null;
  readonly setOpen: (open: Open | null) => void;
  /** Why the last word did not reach the server, said in the open row. */
  readonly problem: string | null;
  /** The column beside the tab already names who each team will likely take. */
  readonly column?: boolean;
}

/** The row's switch: opening it, choosing in it, and closing once the answer is in. */
function useSwitch({ row, onSay, open, setOpen }: RowProps) {
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const close = (): void => {
    refocus(button.current, panel.current);
    setOpen(null);
  };
  // An answer that failed leaves the old word, so the switch stays open.
  useLayoutEffect(() => {
    if (open?.asked !== null && !row.saying && row.presence === open?.asked) close();
  }, [open, row.saying, row.presence]);
  const choose = (presence: Presence): void => {
    if (row.slot === null || onSay === null) return;
    if (presence === row.presence) {
      close();
      return;
    }
    setOpen({ id: row.managerId, asked: presence });
    onSay(row.slot, presence);
  };
  const toggle = (): void => setOpen(open === null ? { id: row.managerId, asked: null } : null);
  return { button, panel, choose, toggle };
}

/** The end of a row's second line: the button to the switch, or with none only the guess
 * that the team is on autopick. */
function RowEnd(props: {
  readonly row: OpponentRow;
  readonly sayable: boolean;
  readonly open: boolean;
  readonly onClick: () => void;
  readonly button: { current: HTMLButtonElement | null };
}) {
  const { row } = props;
  if (props.sayable) {
    return <WhoButton row={row} open={props.open} onClick={props.onClick} button={props.button} />;
  }
  if (!likelyAutopick(row)) return null;
  return (
    <span class="otc-badge" title={`${percent(row.autopick ?? 0)} likely`}>
      Likely autopick
    </span>
  );
}

/** What the manager's past drafts show. */
export function Habits({ row }: { readonly row: OpponentRow }): JSX.Element | null {
  if (row.habits.length === 0) return null;
  return (
    <ul class="otc-opp-habits" aria-label={`${row.name} in past drafts`}>
      {row.habits.map((habit) => (
        <li key={habit}>{habit}</li>
      ))}
    </ul>
  );
}

/** What stays under a row: habits from past drafts (when `habits`), and likely picks. */
function Under({ row, picks, habits, brief, column }: RowProps & { readonly habits: boolean }) {
  return (
    <>
      {column ? null : <MateSaid managerId={row.managerId} />}
      {habits ? <Habits row={row} /> : null}
      <LikelyChips likely={column ? [] : row.likely} />
      {picks.map((pick) => (
        <div class="otc-opp-likely" key={pick.pickNo} data-brief={String(brief)}>
          {picks.length > 1 ? <span class="otc-opp-at num">At {pick.pick}</span> : null}
          <LikelyChips likely={pick.likely} short={brief} />
        </div>
      ))}
    </>
  );
}

/** When the team picks next; in an auction, what it has left. */
function TopEnd({ row }: { readonly row: OpponentRow }): JSX.Element {
  if (row.money) return <MoneyLeft money={row.money} />;
  const next = row.nextPick === null ? "no picks left" : `picks ${row.nextPick}`;
  return <span class="otc-opp-pick num">{row.budget ?? next}</span>;
}

function Opponent(props: RowProps) {
  const { row, busy, open, problem } = props;
  const { button, panel, choose, toggle } = useSwitch(props);
  const sayable = props.onSay !== null && row.slot !== null;
  return (
    <article
      class="otc-opp"
      aria-label={row.name}
      data-clock={row.onTheClock ? "true" : "false"}
      data-after={row.beforeMe || row.onTheClock ? "false" : "true"}
      data-standing={row.money?.standing}
    >
      <div class="otc-opp-top">
        <span class="otc-opp-name" title={row.name}>
          {row.name}
        </span>
        {row.onTheClock ? (
          <span class="otc-badge" data-kind="clock">
            On the clock
          </span>
        ) : null}
        <TopEnd row={row} />
      </div>
      {row.money ? <CanBid money={row.money} /> : null}
      <div class="otc-opp-sub">
        <Roster row={row} />
        <RowEnd row={row} sayable={sayable} open={open !== null} onClick={toggle} button={button} />
      </div>
      {sayable && open !== null ? (
        <div ref={panel}>
          <PresenceControl row={row} busy={busy} onChoose={choose} />
          {problem === null ? null : (
            <div class="otc-notice" data-kind="problem" role="alert">
              {problem}
            </div>
          )}
        </div>
      ) : null}
      {/* With no switch to open, habits have nowhere to wait, so they stay in view. */}
      <Under {...props} habits={props.column || !sayable || open !== null || row.onTheClock} />
    </article>
  );
}

/** Every team in one list beside the column; otherwise those before the person's next
 * turn, then the rest under a divider. */
function Lists(props: {
  readonly column: boolean;
  readonly all: readonly OpponentRow[];
  readonly before: JSX.Element | null;
  readonly after: JSX.Element | null;
  readonly divider: string | null;
  readonly list: (rows: readonly OpponentRow[], later: boolean) => JSX.Element | null;
}): JSX.Element | null {
  if (props.column) return props.list(props.all, false);
  return (
    <>
      {props.before}
      {props.divider === null ? null : <span class="otc-divider otc-label">{props.divider}</span>}
      {props.after}
    </>
  );
}

export interface OpponentsTabProps {
  readonly opponents: OpponentsView;
  readonly hasMe: boolean;
  readonly onSayPresence: SayPresence | undefined;
  /** The column of teams picking before the person is on screen (`Rails.tsx`): the tab
   * then repeats none of it, and shows every team in two columns. */
  readonly column?: boolean;
}

/** How the website draws the tab where the column has no room (`dashboard/OpponentsPhone.tsx`,
 * #3078). None in the extension's panel. An auction has no picks to name and keeps the list. */
export const OpponentsLook = createContext<ComponentType<OpponentsTabProps> | null>(null);

export function OpponentsTab(props: OpponentsTabProps): JSX.Element {
  const Look = useContext(OpponentsLook);
  const { rows } = props.opponents;
  if (rows.length === 0) return <Empty>No other teams to show.</Empty>;
  const own = Look !== null && props.column !== true && rows.every((row) => row.budget === null);
  return own ? <Look {...props} /> : <OpponentsList {...props} />;
}

function OpponentsList({
  opponents,
  hasMe,
  onSayPresence,
  column = false,
}: OpponentsTabProps): JSX.Element {
  // Kept by team, not by place: the list is redrawn and reordered at every pick.
  const [open, setOpen] = useState<Open | null>(null);
  const onSay = opponents.canSay && onSayPresence !== undefined ? onSayPresence : null;
  const busy = opponents.rows.some((row) => row.saying);
  const before = opponents.rows.filter((row) => row.beforeMe || row.onTheClock);
  const after = opponents.rows.filter((row) => !(row.beforeMe || row.onTheClock));
  const problem = onSay === null ? null : opponents.sayProblem;
  const inRow = opponents.rows.some((row) => row.managerId === open?.id && row.slot !== null);
  const list = (rows: readonly OpponentRow[], later: boolean): JSX.Element | null =>
    rows.length === 0 ? null : (
      <div class="otc-opps" data-after={later ? "true" : "false"} data-column={String(column)}>
        {rows.map((row) => (
          <Opponent
            row={row}
            column={column}
            picks={
              later || column ? [] : opponents.upcoming.filter((p) => p.managerId === row.managerId)
            }
            key={row.managerId}
            brief={opponents.onMyTurn !== undefined}
            busy={busy}
            onSay={onSay}
            open={open?.id === row.managerId ? open : null}
            setOpen={setOpen}
            problem={open?.id === row.managerId ? problem : null}
          />
        ))}
      </div>
    );
  return (
    <div class="otc-fade">
      {!column && hasMe && before.length > 0 ? (
        <>
          <span class="otc-label">
            {beforeYou(before.length, opponents.notStarted, opponents.onMyTurn === "twice")}
          </span>
          <AsIf opponents={opponents} />
        </>
      ) : null}
      {problem !== null && !inRow ? (
        <div class="otc-notice" data-kind="problem" role="alert">
          {problem}
        </div>
      ) : null}
      <Lists
        column={column}
        all={opponents.rows}
        before={list(before, false)}
        after={list(after, true)}
        divider={hasMe && before.length > 0 && after.length > 0 ? laterTeams(opponents) : null}
        list={list}
      />
      {opponents.note ? <Notes notes={[opponents.note]} /> : null}
    </div>
  );
}
