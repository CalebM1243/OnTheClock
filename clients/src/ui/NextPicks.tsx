/** On the best-pick card, whom the person would probably get at the next two turns: a row
 * for each player of a toss-up, so they can be compared, or one for a clear best pick. The
 * website and the panel in a draft room each make theirs with `nextPicks`. */
import type { ComponentChildren, ComponentType, JSX } from "preact";
import { useId, useState } from "preact/hooks";

import type { NextRow, NextTurnView, NextView } from "../core/next-picks";
import { surname } from "../core/view";
import { Pos } from "./words";

/** A name in the table; the website's opens the player's page. */
export type NameOf = ComponentType<{
  readonly player: NextTurnView["players"][number];
  readonly position: NextTurnView["position"];
  readonly children: ComponentChildren;
}>;

/** Where the id of the draft the fold was last opened in is kept. */
export interface FoldMemory {
  readonly read: () => string | null;
  readonly write: (draftId: string) => void;
}

export const NEXT_PICKS_CSS = `
.otd-next { display: flex; flex-direction: column; gap: 4px; padding-top: 8px; border-top: 1px solid color-mix(in srgb, var(--text) 14%, transparent); font-size: var(--ot-text-sm); }
.otd-next p { margin: 0; }
.otd-next-says { display: flex; align-items: flex-end; justify-content: space-between; gap: 8px; }
.otd-next-title { font-size: var(--ot-text-md); font-weight: 700; }
.otd-next-how { color: var(--soft); font-size: var(--ot-text-xs); }
.otd-next table { width: 100%; border-collapse: collapse; }
.otd-next :is(th, td) { padding: 3px 4px 3px 0; text-align: left; vertical-align: baseline; line-height: 24px; overflow-wrap: break-word; }
.otd-next thead th { color: var(--soft); font-size: var(--ot-text-xs); font-weight: 600; }
.otd-next tbody tr { border-top: 1px solid color-mix(in srgb, var(--text) 10%, transparent); }
.otd-next tbody th { font-weight: 650; }
.otd-next th:first-child { width: 22%; } .otd-next thead th + th { width: 39%; }
.otd-next-cell { display: flex; flex-wrap: wrap; column-gap: 14px; }
.otd-next-one { display: flex; flex-wrap: wrap; align-items: baseline; column-gap: 4px; min-width: 0; }
.otd-next-one + .otd-next-one { color: var(--soft); }
.otd-next .ot-tapname { min-height: 24px; }
/* A short phone on the person's turn: the card closes up, so the next option stays in sight. */
@media (max-width: 600px) and (max-height: 740px) {
  .otc-card-lead[data-turn="true"]:has(.otd-next) { gap: 4px; padding-bottom: 8px; margin-bottom: -10px; }
  .otc-card-lead[data-turn="true"]:has(.otd-next) .otc-reasons-row[data-open="false"] > ul { min-height: 1.35em; max-height: 1.35em; }
  .otc-card-lead[data-turn="true"] .otd-next { padding-top: 4px; line-height: 16px; }
}
/* A short laptop screen: the answers run on after one another, so two more options fit. */
@media (min-width: 601px) and (max-height: 800px) {
  .otc-card-lead[data-turn="true"]:has(.otd-next) { gap: 6px; margin-bottom: -8px; }
  .otc-card-lead[data-turn="true"] .otd-next-says p { display: inline; margin-right: 0.6em; }
  .otc-card-lead[data-turn="true"] .otd-next-says { align-items: center; }
  .otc-card-lead[data-turn="true"] .otd-next-says button { margin-block: -12px; }
}
/* A phone: the likeliest one, and the second with the rest of "Why". */
@media (max-width: 600px) { .otc-reasons-row[data-open="false"] ~ .otd-next .otd-next-one + .otd-next-one { display: none; } }
`;

/** The position, and its likeliest one or two players by surname, as on the toss-up's tiles. */
function Cell(props: { readonly turn: NextTurnView; readonly Name: NameOf }): JSX.Element {
  const { turn, Name } = props;
  return (
    <td class="num">
      <div class="otd-next-cell">
        {turn.players.map((one, place) => (
          <span class="otd-next-one" key={one.playerId}>
            {place > 0 ? <span class="otc-sr">or</span> : <Pos position={turn.position} />}
            <Name player={one} position={turn.position}>
              {surname(one.name, turn.position)}
            </Name>
            <span>{one.times}</span>
          </span>
        ))}
      </div>
    </td>
  );
}

/** The players who lead to the very same picks (as two receivers often do) share a row. */
function shared(rows: readonly NextRow[]): readonly (readonly [NextRow, ...NextRow[]])[] {
  const groups = new Map<string, [NextRow, ...NextRow[]]>();
  for (const row of rows) {
    const key = JSON.stringify(row.turns);
    const group = groups.get(key);
    if (group === undefined) groups.set(key, [row]);
    else group.push(row);
  }
  return [...groups.values()];
}

function Row(props: {
  readonly rows: readonly [NextRow, ...NextRow[]];
  readonly turns: readonly NextTurnView[];
  readonly Name: NameOf;
}) {
  const [first] = props.rows;
  return (
    <tr>
      <th scope="row">{props.rows.map((row) => surname(row.name, row.position)).join(" or ")}</th>
      {props.turns.map(({ pickNo }) => {
        const turn = first.turns.find((one) => one.pickNo === pickNo);
        return turn === undefined ? (
          <td key={pickNo} />
        ) : (
          <Cell key={pickNo} turn={turn} Name={props.Name} />
        );
      })}
    </tr>
  );
}

/** Whether the fold is open, and the way to turn it: once opened, it stays open for the
 * rest of this draft on this device. */
function useFold(draftId: string, memory: FoldMemory): readonly [boolean, () => void] {
  const [openIn, setOpenIn] = useState(memory.read);
  const open = openIn === draftId;
  const turnOver = (): void => {
    const to = open ? "" : draftId;
    memory.write(to);
    setOpenIn(to);
  };
  return [open, turnOver];
}

function Table(props: {
  readonly next: NextView;
  readonly turns: readonly NextTurnView[];
  readonly titled: string;
  readonly Name: NameOf;
}) {
  const { next, turns, Name } = props;
  return (
    <>
      <table aria-labelledby={props.titled}>
        <thead>
          <tr>
            <th scope="col">If you take</th>
            {turns.map((turn) => (
              <th scope="col" class="num" key={turn.pickNo}>
                At {turn.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {shared(next.rows).map((rows) => (
            <Row key={rows[0].playerId} rows={rows} turns={turns} Name={Name} />
          ))}
        </tbody>
      </table>
      <p class="otd-next-how">
        {`The number: how often you got him in ${turns[0]?.runs} tries of the rest of the draft.`}
      </p>
    </>
  );
}

function NextPicks(props: {
  readonly next: NextView;
  readonly Name: NameOf;
  readonly memory: FoldMemory;
}): JSX.Element {
  const { next } = props;
  const title = useId();
  const [open, turnOver] = useFold(next.draftId, props.memory);
  // Every row is about the same turns, but one of them may have found nobody at one.
  const turns = next.rows.reduce<readonly NextTurnView[]>(
    (most, row) => (row.turns.length > most.length ? row.turns : most),
    [],
  );
  const shown = open && turns.length > 0;
  return (
    <div class="otd-next">
      {shown ? (
        <p class="otd-next-title" id={title}>
          Who you'd probably get next
        </p>
      ) : null}
      <div class="otd-next-says">
        <div>
          {next.says.map((line) => (
            <p key={line}>{line}</p>
          ))}
        </div>
        {turns.length === 0 ? null : (
          <button type="button" class="otc-reasons-why" aria-expanded={open} onClick={turnOver}>
            {open ? "Hide" : "Show who"}
          </button>
        )}
      </div>
      {shown ? <Table next={next} turns={turns} titled={title} Name={props.Name} /> : null}
    </div>
  );
}

/** The piece for `NextPicksSlot`, with the page's own names and its own memory. */
export function nextPicks(
  Name: NameOf,
  memory: FoldMemory,
): ComponentType<{ readonly next: NextView }> {
  return ({ next }) => <NextPicks next={next} Name={Name} memory={memory} />;
}
