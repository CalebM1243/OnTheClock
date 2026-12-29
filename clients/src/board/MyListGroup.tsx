/** "My list" on My notes: the listed players in the person's own order, moved with two
 * buttons or dragged by a handle. */
import type { JSX } from "preact";
import { useLayoutEffect, useRef, useState } from "preact/hooks";

import type { BoardOut, BoardPlayer } from "../core/api.gen";
import { inOrder } from "../core/list-order";
import { PlayerRow, type NoteActions } from "./views";

/** `players` with the one at `from` standing where `to` stood. */
export function moved<T>(players: readonly T[], from: T, to: T): T[] {
  const next = players.filter((p) => p !== from);
  next.splice(players.indexOf(to), 0, from);
  return next;
}

interface Props {
  readonly board: BoardOut;
  readonly notes: NoteActions;
  /** The listed players on this board. */
  readonly rows: readonly BoardPlayer[];
  /** Every listed player's id, those off this board too: a move keeps their places. */
  readonly listed: readonly string[];
}

export function MyListGroup(props: Props): JSX.Element {
  const { board, notes, listed } = props;
  const order = notes.listOrder;
  const players = order?.players ?? null;
  const byValue = [...props.rows].sort((a, b) => a.valueRank - b.valueRank);
  const rows = inOrder(byValue, players ?? [], (p) => p.playerId);
  const moves = useMoves(rows, (from, to) => {
    const full = inOrder(listed, players ?? [], (id) => id);
    order?.set(moved(full, from.playerId, to.playerId));
  });
  const top = useOnAddress("#my-list");
  return (
    <div class="otb-group otb-mylist" ref={top}>
      <h3>
        My list <span class="otb-tier-size">{rows.length}</span>
      </h3>
      <OrderTrouble order={order} />
      <ol class="otb-rows">
        {rows.map((p, at) => (
          <PlayerRow key={p.playerId} player={p} board={board} notes={notes} place={at + 1} sayTag>
            {players !== null && rows.length > 1 && (
              <MoveButtons
                name={p.name}
                id={p.playerId}
                first={at === 0}
                last={at === rows.length - 1}
                moves={moves}
              />
            )}
          </PlayerRow>
        ))}
      </ol>
      <p class="ot-sr" role="status">
        {moves.said}
      </p>
    </div>
  );
}

/** Brought into sight when the page was opened at this address. */
function useOnAddress(hash: string) {
  const at = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (location.hash === hash) at.current?.scrollIntoView?.();
  }, [hash]);
  return at;
}

function OrderTrouble({ order }: { readonly order: NoteActions["listOrder"] }): JSX.Element | null {
  if (order?.saveFailed === true)
    return (
      <p class="otd-problem" role="alert">
        Your order wasn't saved.{" "}
        <button type="button" class="otb-link" onClick={order.retry}>
          Try again
        </button>
      </p>
    );
  if (order?.readFailed === true && order.players === null)
    return (
      <p class="otb-empty">Your list's order couldn't be read, so it can't be changed just now.</p>
    );
  return null;
}

/** Moving a row: the focus stays on the button pressed, and where he went is said. */
function useMoves(
  rows: readonly BoardPlayer[],
  move: (from: BoardPlayer, to: BoardPlayer) => void,
) {
  const [said, setSaid] = useState("");
  const focus = useRef<HTMLElement | null>(null);
  useLayoutEffect(() => {
    focus.current?.focus();
    focus.current = null;
  });
  const to = (id: string, at: number, button: HTMLElement | null): void => {
    const from = rows.find((p) => p.playerId === id);
    const target = rows[at];
    if (from === undefined || target === undefined || from === target) return;
    focus.current = button;
    setSaid(`${from.name} is now ${at + 1} of ${rows.length}.`);
    move(from, target);
  };
  const step = (id: string, by: number, button: HTMLElement): void => {
    to(id, rows.findIndex((p) => p.playerId === id) + by, button);
  };
  return { said, step, drop: (id: string, at: number) => to(id, at, null) };
}

function MoveButtons(props: {
  readonly id: string;
  readonly name: string;
  readonly first: boolean;
  readonly last: boolean;
  readonly moves: ReturnType<typeof useMoves>;
}): JSX.Element {
  const { id, name, moves } = props;
  return (
    <div class="otb-moves">
      <Handle onDrop={(at) => moves.drop(id, at)} />
      {([-1, 1] as const).map((by) => (
        <button
          key={by}
          type="button"
          class="otb-move"
          // Not `disabled`: the focus stays on a button that has nowhere further to go.
          aria-disabled={by < 0 ? props.first : props.last}
          aria-label={`Move ${by < 0 ? "up" : "down"}: ${name}`}
          onClick={(e) => moves.step(id, by, e.currentTarget)}
        >
          <span aria-hidden="true">{by < 0 ? "↑" : "↓"}</span>
        </button>
      ))}
    </div>
  );
}

/** The row a drag at height `y` would put him in: how many other rows start above it. */
export function dropAt(middles: readonly number[], y: number): number {
  return middles.filter((middle) => middle < y).length;
}

/** For a finger or a mouse; the buttons do the same from a keyboard. */
function Handle({ onDrop }: { readonly onDrop: (at: number) => void }): JSX.Element {
  const others = (handle: Element): Element[] => {
    const row = handle.closest("li");
    return [...(row?.parentElement?.children ?? [])].filter((li) => li !== row);
  };
  const at = (event: PointerEvent & { currentTarget: Element }): number => {
    const middles = others(event.currentTarget).map((li) => {
      const box = li.getBoundingClientRect();
      return box.top + box.height / 2;
    });
    return dropAt(middles, event.clientY);
  };
  const mark = (handle: Element, on: boolean): void => {
    handle.closest("li")?.toggleAttribute("data-dragged", on);
  };
  return (
    <span
      class="otb-handle"
      aria-hidden="true"
      title="Drag to move"
      onPointerDown={(e) => {
        e.preventDefault();
        e.currentTarget.setPointerCapture?.(e.pointerId);
        mark(e.currentTarget, true);
      }}
      onPointerUp={(e) => {
        if (e.currentTarget.closest("li[data-dragged]") === null) return;
        mark(e.currentTarget, false);
        onDrop(at(e));
      }}
      onPointerCancel={(e) => mark(e.currentTarget, false)}
    >
      ⠿
    </span>
  );
}
