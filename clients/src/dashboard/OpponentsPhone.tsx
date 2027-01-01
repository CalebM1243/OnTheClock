/** The Opponents tab of the website's live and practice drafts where the left column has no
 * room (#3078): a team in two or three lines, its likeliest pick with a face and a chance, and
 * the rest behind a tap. The extension's panel keeps `ui/Opponents.tsx`'s own list. */
import type { ComponentChildren, JSX } from "preact";
import { useId, useState } from "preact/hooks";

import type { Presence } from "../core/api.gen";
import { percent } from "../core/format";
import type { OpponentRow, OpponentsView } from "../core/view";
import { Notes } from "../ui/common";
import { MateSaid } from "../ui/mate-said";
import {
  Habits,
  likelyAutopick,
  OpponentsLook,
  PresenceControl,
  type OpponentsTabProps,
} from "../ui/Opponents";
import { beforeYou, laterTeams, Likely } from "../ui/Rails";
import { Roster } from "../ui/words";

export { OPPONENTS_CSS } from "./opponents.styles";

/** Draws the tab this way in the panel inside. */
export function WithFaces({ children }: { readonly children: ComponentChildren }): JSX.Element {
  return <OpponentsLook.Provider value={OpponentsPhone}>{children}</OpponentsLook.Provider>;
}

/** Who a team will likely take, for each of its picks before the person's turn. */
function picksOf(row: OpponentRow, opponents: OpponentsView) {
  const picks = opponents.upcoming.filter((pick) => pick.managerId === row.managerId);
  const all = picks.length > 0 ? picks : [{ pick: row.nextPick, likely: row.likely }];
  return all.filter((one) => one.likely.length > 0);
}

/** One line on who picks first; on the person's turn also what the chances suppose. */
function lead(teams: number, opponents: OpponentsView): string {
  const words = beforeYou(teams, opponents.notStarted, opponents.onMyTurn === "twice");
  if (opponents.onMyTurn === undefined) return words;
  const short = words.replace(/ picks? (before|after)/, " $1");
  return `${short}, if you take none of these`;
}

/** "autopick", when the person said so or we think so. */
function Autopick({ row }: { readonly row: OpponentRow }): JSX.Element | null {
  const likely = likelyAutopick(row);
  if (!likely && row.presence !== "autopick") return null;
  const title = likely ? `${percent(row.autopick ?? 0)} likely` : undefined;
  return (
    <span class="otd-opp-auto" title={title}>
      {likely ? <span class="otc-sr">Likely on </span> : null}
      autopick
    </span>
  );
}

/** What a tap opens: your note, past drafts, and who makes the team's picks. */
function More(props: {
  readonly row: OpponentRow;
  readonly busy: boolean;
  readonly problem: string | null;
  readonly onSay: ((presence: Presence) => void) | null;
}): JSX.Element {
  const { row, onSay } = props;
  return (
    <>
      <MateSaid managerId={row.managerId} />
      <Habits row={row} />
      {onSay === null ? null : (
        <div class="otd-opp-who">
          <span aria-hidden="true">Who picks</span>
          <PresenceControl row={row} busy={props.busy} onChoose={onSay} />
        </div>
      )}
      {props.problem === null ? null : (
        <div class="otc-notice" data-kind="problem" role="alert">
          {props.problem}
        </div>
      )}
    </>
  );
}

function Team(props: {
  readonly row: OpponentRow;
  readonly opponents: OpponentsView;
  readonly open: boolean;
  readonly onToggle: () => void;
  readonly busy: boolean;
  readonly problem: string | null;
  readonly onSay: ((presence: Presence) => void) | null;
}): JSX.Element {
  const { row, open } = props;
  const id = useId();
  const picks = picksOf(row, props.opponents);
  return (
    <li
      class="otd-opp"
      data-open={String(open)}
      data-clock={String(row.onTheClock)}
      aria-label={row.name}
    >
      <button
        type="button"
        class="otd-opp-top ot-cover"
        aria-expanded={open ? "true" : "false"}
        aria-controls={id}
        onClick={props.onToggle}
      >
        <span class="otd-opp-name">{row.name}</span>
        {row.onTheClock ? (
          <span class="otc-badge" data-kind="clock">
            On the clock
          </span>
        ) : null}
        <Autopick row={row} />
        <Roster row={row} />
        {picks.length === 0 ? (
          <span class="otd-opp-next num">
            <span class="otc-sr">picks </span>
            {row.nextPick ?? "none left"}
          </span>
        ) : null}
        <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
          <path d={open ? "m18 15-6-6-6 6" : "m6 9 6 6 6-6"} />
        </svg>
      </button>
      <div id={id} class="otd-opp-body">
        <Likely groups={picks} most={open ? 3 : picks.length > 1 ? 1 : 2} />
        {open ? (
          <More row={row} busy={props.busy} problem={props.problem} onSay={props.onSay} />
        ) : null}
      </div>
    </li>
  );
}

function OpponentsPhone({ opponents, hasMe, onSayPresence }: OpponentsTabProps): JSX.Element {
  // Kept by team, not by place: the list is redrawn and reordered at every pick. A team the
  // person has not touched is open while it is on the clock.
  const [touched, setTouched] = useState<ReadonlyMap<string, boolean>>(new Map());
  const [asked, setAsked] = useState<string | null>(null);
  const say = opponents.canSay ? onSayPresence : undefined;
  const busy = opponents.rows.some((row) => row.saying);
  const problem = say === undefined ? null : opponents.sayProblem;
  const isOpen = (row: OpponentRow): boolean => touched.get(row.managerId) ?? row.onTheClock;
  const inRow = opponents.rows.some((row) => row.managerId === asked && isOpen(row));
  const before = opponents.rows.filter((row) => row.beforeMe || row.onTheClock);
  const after = opponents.rows.filter((row) => !(row.beforeMe || row.onTheClock));
  const list = (rows: readonly OpponentRow[], later: boolean): JSX.Element | null =>
    rows.length === 0 ? null : (
      <ol class="otd-opps" data-after={String(later)}>
        {rows.map((row) => {
          const { managerId, slot } = row;
          const choose = (presence: Presence): void => {
            if (slot === null || presence === row.presence) return;
            setAsked(managerId);
            say?.(slot, presence);
          };
          return (
            <Team
              key={managerId}
              row={row}
              opponents={opponents}
              open={isOpen(row)}
              onToggle={() => setTouched(new Map(touched).set(managerId, !isOpen(row)))}
              busy={busy}
              problem={asked === managerId ? problem : null}
              onSay={say === undefined || slot === null ? null : choose}
            />
          );
        })}
      </ol>
    );
  return (
    <div class="otc-fade">
      {hasMe && before.length > 0 ? (
        <span class="otc-label">{lead(before.length, opponents)}</span>
      ) : null}
      {problem !== null && !inRow ? (
        <div class="otc-notice" data-kind="problem" role="alert">
          {problem}
        </div>
      ) : null}
      {list(before, false)}
      {hasMe && before.length > 0 && after.length > 0 ? (
        <span class="otc-divider otc-label">{laterTeams(opponents)}</span>
      ) : null}
      {list(after, true)}
      {opponents.note ? <Notes notes={[opponents.note]} /> : null}
    </div>
  );
}
