/** "Compare the two", a fold under a change or a close call: both players side by side
 * (compare.ts). */
import { compareMore } from "../site/links-to";
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { TapName } from "../player/Tap";

import type { LineupSwapOut } from "../core/api.gen";
import { compare, type CompareOptions, type CompareRow, type Comparison } from "./compare";

function Row(props: {
  readonly row: CompareRow;
  readonly players: Comparison["players"];
}): JSX.Element {
  const { row, players } = props;
  return (
    <tr>
      <th scope="row">
        {row.label}
        {row.hint !== undefined && <small>{row.hint}</small>}
      </th>
      {row.values.map((value, i) => (
        <td key={players[i]?.playerId}>
          {value}
          {(row.under?.[i] ?? "") !== "" && <small>{row.under?.[i]}</small>}
        </td>
      ))}
    </tr>
  );
}

/** The players side by side, and the closing words where there are any. */
export function CompareTable(props: { readonly of: Comparison }): JSX.Element {
  const { players, rows, verdict } = props.of;
  return (
    <>
      <table>
        <colgroup>
          <col class="otl-compare-label" />
          {players.map((p) => (
            <col key={p.playerId} />
          ))}
        </colgroup>
        <thead>
          <tr>
            <td />
            {players.map((p) => (
              <th key={p.playerId} scope="col">
                <TapName player={p} />
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <Row key={row.label} row={row} players={players} />
          ))}
        </tbody>
      </table>
      {verdict !== "" && <p>{verdict}</p>}
    </>
  );
}

export function ComparePanel(props: {
  readonly swap: LineupSwapOut;
  readonly options: CompareOptions;
  /** The site the lineup is on: more players can be set side by side by Sleeper's ids. */
  readonly site?: string | undefined;
  readonly children: JSX.Element;
}): JSX.Element {
  // The table is built only while the fold is open, so a closed one holds no second copy.
  const [open, setOpen] = useState(false);
  const { players, rows, verdict } = compare(props.swap, props.options);
  const names = players.map((p) => p.name).join(" and ");
  return (
    <div class="otl-compare">
      <div class="otl-row">{props.children}</div>
      <details class="ots-about otl-compare-fold" onToggle={(e) => setOpen(e.currentTarget.open)}>
        <summary aria-label={`Compare the two: ${names}`}>
          <span>Compare the two</span>
        </summary>
        {open && <CompareTable of={{ players, rows, verdict }} />}
        {open && props.site === "sleeper" && (
          <p>
            <a class="ots-asked" href={compareMore(players.map((p) => p.playerId))}>
              Compare up to four
            </a>
          </p>
        )}
      </details>
    </div>
  );
}
