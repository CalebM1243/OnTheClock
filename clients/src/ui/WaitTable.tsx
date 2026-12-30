/** The website's "what waiting costs" table and line (core/waiting.ts). The extension
 * gives no view here and keeps its "Likely gone" line. */
import { createContext, type ComponentChildren, type JSX } from "preact";
import { useContext } from "preact/hooks";

import type { OddsView } from "../core/view";
import { waitLine, waitRows, type WaitRow } from "../core/waiting";

export const WaitContext = createContext<OddsView | null>(null);

/** The line under the best pick's reasons, on the person's turn only. */
export function WaitLine({ mine }: { readonly mine: boolean }): JSX.Element | null {
  const odds = useContext(WaitContext);
  const line = mine && odds !== null ? waitLine(odds) : null;
  return line === null ? null : <p class="otc-waitline">{line}</p>;
}

function Bars(props: { readonly row: WaitRow; readonly most: number }): JSX.Element {
  const width = (points: number): string =>
    `${Math.round((100 * Math.max(0, points)) / Math.max(1, props.most))}%`;
  return (
    <span class="otc-wait-bars" aria-hidden="true">
      <span style={{ width: width(props.row.now) }} />
      <span style={{ width: width(props.row.later) }} />
    </span>
  );
}

/** A row for each position, in place of `children` where there is a table to show. */
export function WaitTable(props: {
  readonly chosen: WaitRow["position"] | null;
  /** A tap narrows the list to the position; the same one again shows everyone. */
  readonly onPick: (position: WaitRow["position"] | null) => void;
  readonly children: ComponentChildren;
}): JSX.Element {
  const odds = useContext(WaitContext);
  const rows = odds === null ? null : waitRows(odds);
  if (odds === null || rows === null) return <>{props.children}</>;
  const most = Math.max(...rows.map((row) => row.now));
  const [from, to] = odds.showNext ? ["At your turn", "The turn after"] : ["Now", "Your next turn"];
  return (
    <section class="otc-wait" aria-label="What waiting costs">
      <p class="otc-wait-head">
        <b>What waiting costs</b>
        <span>
          {from} → {to}, the best one's points
        </span>
      </p>
      <ul>
        {rows.map((row) => (
          <li key={row.position}>
            <button
              type="button"
              class="otc-wait-row"
              data-full={row.full === null ? undefined : "true"}
              aria-pressed={props.chosen === row.position}
              aria-label={`${row.position}: ${row.now} to ${row.later}, ${row.drop} less${
                row.full === null ? "" : `, ${row.full}`
              }`}
              onClick={() => props.onPick(props.chosen === row.position ? null : row.position)}
            >
              <span class="otc-wait-pos">{row.position}</span>
              <Bars row={row} most={most} />
              <span class="otc-wait-num num">
                {row.now} → {row.later}
              </span>
              <b class="otc-wait-drop num">{row.drop === 0 ? "0" : `−${row.drop}`}</b>
              <small>{row.full ?? (row.gone > 0 ? `${row.gone} likely gone` : "")}</small>
            </button>
          </li>
        ))}
      </ul>
      <p class="otc-wait-note">
        A filled position still counts for byes and your bench, so the advice may differ.
      </p>
    </section>
  );
}
