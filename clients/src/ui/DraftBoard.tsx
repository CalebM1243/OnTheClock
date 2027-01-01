/** The whole draft at a glance: a column for each team, a row for each round (in an auction
 * each team's players in the order it bought them). Drawn from the board the live channel
 * already sends, so it asks the server for nothing. */
import type { JSX } from "preact";
import { useLayoutEffect, useRef } from "preact/hooks";

import type { DraftPick } from "../core/api.gen";
import { shortName } from "../core/format";
import { draftName } from "../core/short-name";
import { TapName, type TapPlayer } from "../player/Tap";
import { SETTLE, useMove } from "./motion";
import { headUrl, logoUrl } from "./PlayerPic";
import { teamColor } from "./team-colors";

export { shortName };

/** The picks as rows of cells, one cell a team (`undefined`: not made). */
export function boardRows(
  picks: readonly DraftPick[],
  teams: number,
  rounds: number,
  auction: boolean,
): readonly (readonly (DraftPick | undefined)[])[] {
  const rows: (DraftPick | undefined)[][] = Array.from({ length: rounds }, () =>
    Array.from({ length: teams }, () => undefined),
  );
  const bought = new Map<number, number>();
  for (const pick of picks) {
    const slot = auction ? (pick.manager.draftSlot ?? pick.draftSlot) : pick.draftSlot;
    const nth = bought.get(slot) ?? 0;
    bought.set(slot, nth + 1);
    const row = rows[auction ? nth : pick.round - 1];
    if (row !== undefined && slot >= 1 && slot <= teams) row[slot - 1] = pick;
  }
  return rows;
}

/** His face (a defense's logo) in the corner; nothing without one: his name is right there.
 * One plain picture, not the lists' `PlayerPic`: a board has up to a few hundred of them,
 * and must scroll as smoothly on an old phone as it did without. */
function Face({ pick }: { readonly pick: DraftPick }): JSX.Element | null {
  const { playerKey, position, nflTeam } = pick.player;
  // The key names the site its id is from ("espn:15847"), so a site without pictures here
  // never gets another man's face. Sleeper's defenses are their club's letters.
  const defense = position === "DEF";
  const src = defense
    ? logoUrl(nflTeam ?? playerKey.slice(playerKey.indexOf(":") + 1))
    : headUrl(playerKey, "sleeper", "s");
  if (src === "") return null;
  return (
    <img
      key={src}
      class="otp-face"
      alt=""
      loading="lazy"
      decoding="async"
      referrerPolicy="no-referrer"
      style={{ background: defense ? "#f8f1e6" : teamColor(nflTeam).fill }}
      onError={(event) => (event.currentTarget.hidden = true)}
      src={src}
    />
  );
}

/** What the board holds of a drafted player, for his view. */
function tapped({ player, round, roundPick, auctionAmount }: DraftPick): TapPlayer {
  const tile =
    auctionAmount === null
      ? { name: "Pick", value: `${round}.${String(roundPick).padStart(2, "0")}` }
      : { name: "Paid", value: `$${auctionAmount}` };
  return {
    playerId: player.playerKey,
    name: player.name,
    position: player.position,
    team: player.nflTeam,
    facts: { tiles: [tile] },
  };
}

/** What an open square says before its pick: a guess, or the person's own plan. */
export interface Guess {
  readonly kind: "likely" | "plan";
  readonly name: string;
  /** The second line ("RB · 22%"); null without one. */
  readonly detail: string | null;
}

function GuessWords(props: {
  readonly guess: Guess;
  readonly now: string | null;
  readonly onOpen?: (() => void) | undefined;
}): JSX.Element {
  const { guess, now, onOpen } = props;
  const words = (
    <>
      {now === null ? null : <span class="otp-cell-now">{now}</span>}
      <span class="otp-sr">{guess.kind === "plan" ? "Your plan: " : "Likely: "}</span>
      <span class="otp-guess-name">{guess.name}</span>
      {guess.detail === null ? null : (
        <>
          <span class="otp-sr">, </span>
          <span class="otp-guess-detail">{guess.detail}</span>
        </>
      )}
    </>
  );
  if (onOpen === undefined) return <span class="otp-guess">{words}</span>;
  return (
    <button type="button" class="otp-guess" onClick={onOpen}>
      {words}
    </button>
  );
}

/** A square whose pick is not made: who is picking, a guess, or nothing. */
function Open(props: {
  readonly now: boolean;
  readonly nowWords: string;
  readonly guess?: Guess | undefined;
  readonly onGuess?: (() => void) | undefined;
}): JSX.Element | null {
  const { now, nowWords, guess, onGuess } = props;
  if (guess === undefined) return now ? <span class="otp-cell-now">{nowWords}</span> : null;
  return (
    <GuessWords
      guess={guess}
      now={now ? nowWords : null}
      onOpen={guess.kind === "likely" ? onGuess : undefined}
    />
  );
}

function Cell(props: {
  readonly pick: DraftPick | undefined;
  readonly mine: boolean;
  readonly now: boolean;
  /** The person's next pick (the live board marks it). */
  readonly next: boolean;
  /** The latest pick of the draft: it settles into its cell when it lands. */
  readonly latest: boolean;
  /** What the cell on the clock says. */
  readonly nowWords: string;
  /** The team that made a traded pick, when it is not the column's own. */
  readonly to?: string | undefined;
  /** What the square says while it is open. */
  readonly guess?: Guess | undefined;
  readonly onGuess?: (() => void) | undefined;
}): JSX.Element {
  const { pick, mine, now, next, to } = props;
  const position = pick?.player.position ?? null;
  const cell = useMove<HTMLTableCellElement>(pick?.pickNo, props.latest ? SETTLE : null);
  return (
    <td
      ref={cell}
      class={pick === undefined ? undefined : "ot-hue"}
      data-pos={position ?? undefined}
      data-mine={mine ? "" : undefined}
      data-now={now || undefined}
      data-next={next || undefined}
      data-guess={props.guess?.kind}
    >
      {pick === undefined ? (
        <Open now={now} nowWords={props.nowWords} guess={props.guess} onGuess={props.onGuess} />
      ) : (
        <>
          <span class="otp-cell-name">
            <TapName player={tapped(pick)}>{draftName(pick.player.name, position)}</TapName>
          </span>
          {to === undefined ? null : <span class="otp-cell-to">to {to}</span>}
          <span class="otp-cell-line">
            <b>{position ?? "?"}</b>
            <span>
              {pick.auctionAmount === null
                ? `${pick.round}.${String(pick.roundPick).padStart(2, "0")}`
                : `$${pick.auctionAmount}`}
            </span>
          </span>
          <Face pick={pick} />
        </>
      )}
    </td>
  );
}

/** Whether any of the row shows in the box. */
function inView(row: HTMLElement | undefined, box: HTMLElement): boolean {
  if (row === undefined) return false;
  const bottom = row.offsetTop + row.offsetHeight;
  return bottom > box.scrollTop && row.offsetTop < box.scrollTop + box.clientHeight;
}

/** Brings the person's column and the round under way into the box, moving only the box.
 * Without a pick on the clock (`round` null: a pause, say) it opens at `opensAt` and then
 * stays where it is. A new round is followed unless the last one was scrolled away. */
function useInView(
  round: number | null,
  opensAt: number,
  live: boolean,
): { current: HTMLDivElement | null } {
  const box = useRef<HTMLDivElement | null>(null);
  useLayoutEffect(() => {
    const el = box.current;
    const mine = el?.querySelector<HTMLElement>("thead [data-mine]");
    if (el && mine) el.scrollLeft = mine.offsetLeft - (el.clientWidth - mine.offsetWidth) / 2;
  }, []);
  // The live board also opens with the pick on the clock in sight, as little moved as
  // that takes (after the column above, so it wins when both don't fit).
  useLayoutEffect(() => {
    const el = box.current;
    const now = live ? el?.querySelector<HTMLElement>("td[data-now]") : null;
    if (!el || !now) return;
    const least = now.offsetLeft + now.offsetWidth - el.clientWidth;
    const most = now.offsetLeft - (el.querySelector<HTMLElement>("tbody th")?.offsetWidth ?? 0);
    el.scrollLeft = Math.max(least, Math.min(most, el.scrollLeft));
  }, []);
  const known = useRef<number | null>(null);
  useLayoutEffect(() => {
    const el = box.current;
    const was = known.current;
    const to = round ?? (was === null ? opensAt : was);
    known.current = to;
    if (el === null || to === was) return;
    const rows = el.querySelectorAll<HTMLElement>("tbody tr");
    const row = rows[to - 1];
    if (row && (was === null || inView(rows[was - 1], el)))
      el.scrollTop = row.offsetTop - el.clientHeight / 2;
  }, [round]);
  return box;
}

export interface BoardTeam {
  readonly slot: number;
  readonly name: string;
}

export interface DraftGridProps {
  readonly teams: readonly BoardTeam[];
  readonly rounds: number;
  /** The person's column; null when their team isn't known. */
  readonly slot: number | null;
  /** The pick under way in a draft with a pick order. */
  readonly clock: { readonly round: number; readonly slot: number } | null;
  readonly auction: boolean;
  readonly picks: readonly DraftPick[];
  /** A traded pick: who made it, and whether that is the person. */
  readonly traded?: (pick: DraftPick) => { readonly name: string; readonly mine: boolean } | null;
  /** What an open square says (the person's own tab only: never a shared board), and what
   * a tap on a likely one does. */
  readonly guess?: ((round: number, column: number) => Guess | undefined) | undefined;
  readonly onGuess?: ((round: number, column: number) => void) | undefined;
  /** Makes each team's name a button (the Monday mock lists its picks). */
  readonly onTeam?: (slot: number) => void;
  /** The live page's board: a quieter mark for the pick on the clock, and only the
   * person's next pick outlined. `opensAt`: the round to open on while no pick is on the
   * clock. */
  readonly live?: {
    readonly next: { readonly round: number; readonly slot: number } | null;
    readonly opensAt: number;
  };
}

export function DraftGrid(props: DraftGridProps): JSX.Element {
  const { teams, slot, clock, auction, picks } = props;
  const box = useInView(clock?.round ?? null, props.live?.opensAt ?? 1, props.live !== undefined);
  const rows = boardRows(picks, teams.length, props.rounds, auction);
  // A keeper of a later round was there before the draft: it is not the latest pick.
  const latest = Math.max(...picks.filter((p) => !p.isKeeper).map((p) => p.pickNo));
  return (
    // Scrolls by itself both ways, so the keyboard must be able to reach it.
    <div
      class={props.live === undefined ? "otp-grid-box" : "otp-grid-box otp-live"}
      ref={box}
      role="region"
      aria-label="Draft board"
      tabIndex={0}
    >
      <table class="otp-board-grid" style={{ "--teams": teams.length }}>
        <thead>
          <tr>
            <th scope="col">
              <span class="otp-sr">{auction ? "Player" : "Round"}</span>
            </th>
            {teams.map((team) => (
              <th
                scope="col"
                key={team.slot}
                data-mine={team.slot === slot ? "" : undefined}
                title={team.name}
              >
                {props.onTeam === undefined ? (
                  team.name
                ) : (
                  <button type="button" onClick={() => props.onTeam?.(team.slot)}>
                    {team.name}
                  </button>
                )}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              <th scope="row">{i + 1}</th>
              {row.map((pick, j) => {
                const trade = pick === undefined ? null : (props.traded?.(pick) ?? null);
                return (
                  <Cell
                    key={j}
                    pick={pick}
                    mine={trade === null ? j + 1 === slot : trade.mine}
                    now={clock?.round === i + 1 && clock.slot === j + 1}
                    next={props.live?.next?.round === i + 1 && props.live.next.slot === j + 1}
                    latest={pick?.pickNo === latest}
                    nowWords={props.live === undefined ? "On the clock" : "picking"}
                    to={trade?.name}
                    guess={pick === undefined ? props.guess?.(i + 1, j + 1) : undefined}
                    onGuess={() => props.onGuess?.(i + 1, j + 1)}
                  />
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
