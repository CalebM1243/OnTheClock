/** On the best-pick card, whom the person would probably get at the next two turns: a row
 * for each player of a toss-up, so they can be compared, or one for a clear best pick. */
import type { JSX } from "preact";
import { useId } from "preact/hooks";

import type { NextRow, NextTurnView, NextView } from "../core/next-picks";
import { surname } from "../core/view";
import { TapName } from "../player/Tap";
import { Pos } from "../ui/words";

export const NEXT_PICKS_CSS = `
.otd-next { display: flex; flex-direction: column; gap: 4px; padding-top: 8px; border-top: 1px solid color-mix(in srgb, var(--text) 14%, transparent); font-size: var(--ot-text-sm); }
.otd-next p { margin: 0; }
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
/* A phone: the likeliest one, and the second with the rest of "Why". */
@media (max-width: 600px) { .otc-reasons-row[data-open="false"] ~ .otd-next .otd-next-one + .otd-next-one { display: none; } }
`;

/** The position, and its likeliest one or two players by surname, as on the toss-up's tiles. */
function Cell({ turn }: { readonly turn: NextTurnView }): JSX.Element {
  return (
    <td class="num">
      <div class="otd-next-cell">
        {turn.players.map((one, place) => (
          <span class="otd-next-one" key={one.playerId}>
            {place > 0 ? <span class="otc-sr">or</span> : <Pos position={turn.position} />}
            <TapName
              player={{
                playerId: one.playerId,
                name: one.name,
                position: turn.position,
                team: one.nflTeam ?? null,
                facts: { tiles: [] },
              }}
            >
              {surname(one.name, turn.position)}
            </TapName>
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
}) {
  const [first] = props.rows;
  return (
    <tr>
      <th scope="row">{props.rows.map((row) => surname(row.name, row.position)).join(" or ")}</th>
      {props.turns.map(({ pickNo }) => {
        const turn = first.turns.find((one) => one.pickNo === pickNo);
        return turn === undefined ? <td key={pickNo} /> : <Cell key={pickNo} turn={turn} />;
      })}
    </tr>
  );
}

export function NextPicks({ next }: { readonly next: NextView }): JSX.Element {
  const title = useId();
  // Every row is about the same turns, but one of them may have found nobody at one.
  const turns = next.rows.reduce<readonly NextTurnView[]>(
    (most, row) => (row.turns.length > most.length ? row.turns : most),
    [],
  );
  const runs = turns[0]?.runs ?? 0;
  return (
    <div class="otd-next">
      <p class="otd-next-title" id={title}>
        Who you'd probably get next
      </p>
      {next.same === null ? null : <p>{next.same}</p>}
      <table aria-labelledby={title}>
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
            <Row key={rows[0].playerId} rows={rows} turns={turns} />
          ))}
        </tbody>
      </table>
      <p class="otd-next-how">
        {`The number: how often you got him in ${runs} tries of the rest of the draft.`}
      </p>
    </div>
  );
}
