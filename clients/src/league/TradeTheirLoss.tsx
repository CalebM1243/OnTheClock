/**
 * Under a checked trade that is good for the person and costs the other team a lot: a line
 * that says so, and the way to the finder's offers for the same players, which are checked
 * for what they cost the other team. Nothing here says what they will answer.
 */
import type { JSX } from "preact";

import type { TradeAnalysisOut, TradePlayerOut, TradeSideOut } from "../core/api.gen";
import { Icon } from "../site/Icon";
import type { NamedPlayer } from "./trade-load";

/** Past this many points a week the trade is a lot to ask of the other team. The finder
 * holds its ideas to the same size on its own number, which is not the one shown here, so
 * the page claims nothing about the ideas. */
export const THEIR_LIMIT = 2;
/** Offers can be looked for at these positions only. */
export const FINDABLE: ReadonlySet<string> = new Set(["QB", "RB", "WR", "TE"]);
/** At most this many players get a button: more would crowd the answer. */
const MOST = 2;

/** The other team and what the trade costs it a week, when that is past the limit and the
 * person's own side doesn't lose (`evenPoints`: below this their change counts as even). */
export function theirLoss(
  analysis: TradeAnalysisOut,
  you: string | null,
  evenPoints: number,
): { readonly them: TradeSideOut; readonly mine: TradeSideOut; readonly weekly: number } | null {
  if (analysis.sides.length !== 2) return null;
  const mine = analysis.sides.find((s) => s.teamId === you);
  const them = analysis.sides.find((s) => s.teamId !== you);
  if (mine === undefined || them === undefined || mine.value <= -evenPoints) return null;
  const weekly = -them.value / Math.max(analysis.weeksCounted, 1);
  // Compared as shown, so "2.0 points" is never said to be more than 2.
  return Math.round(weekly * 10) / 10 > THEIR_LIMIT ? { them, mine, weekly } : null;
}

/** The players the person would get that offers can be looked for. */
export function wanted(mine: TradeSideOut): readonly TradePlayerOut[] {
  return mine.gets
    .filter((p) => p.unrated !== true && FINDABLE.has(p.position ?? ""))
    .slice(0, MOST);
}

export function TheirLoss(props: {
  readonly analysis: TradeAnalysisOut;
  readonly you: string | null;
  readonly evenPoints: number;
  /** Ask for offers for one player; null where this league has no ideas. */
  readonly onFind: ((player: NamedPlayer) => void) | null;
}): JSX.Element | null {
  const { onFind } = props;
  const loss = theirLoss(props.analysis, props.you, props.evenPoints);
  if (loss === null) return null;
  const players = onFind === null ? [] : wanted(loss.mine);
  return (
    <div class="otl-their-loss">
      <p>
        <strong>A lot to ask.</strong> By our numbers this costs {loss.them.label}{" "}
        {loss.weekly.toFixed(1)} points a week.
      </p>
      {onFind !== null &&
        players.map((p) => (
          <button
            key={p.playerId}
            type="button"
            class="otl-loss-find"
            onClick={() => onFind({ kind: "get", playerId: p.playerId, name: p.name })}
          >
            See other offers for {p.name}
            <Icon name="chevron-right" />
          </button>
        ))}
    </div>
  );
}
