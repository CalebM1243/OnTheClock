/**
 * One position's tiers as a chart (issue #2115): a row each, a dot at his projected points and
 * a line where his usual pick would put him. Rows of HTML, so it can be read out and enlarged;
 * the dots and lines only repeat the numbers. Loaded with `import()` when Chart is first
 * pressed (ChartChoice.tsx).
 */
import type { JSX } from "preact";
import { useContext, useEffect, useMemo, useRef, useState } from "preact/hooks";

import type { BoardOut, BoardPlayer } from "../core/api.gen";
import { CallMark } from "../calls/CallMark";
import { listTag } from "../core/my-list";
import { bareId } from "../core/player-id";
import { shortName } from "../core/short-name";
import { Tap, withNames } from "../player/Tap";
import type { TierData } from "../share/tier-card";
import { Icon } from "../site/Icon";
import { StarShape } from "../ui/tags";
import { DraftSpotContext } from "./DraftOrder";
import type { PositionFilter } from "./model";
import { chartOf, type Chart, type ChartRow } from "./tier-chart";
import { boardFacts } from "./facts";
import { AuctionContext, KeptContext, type NoteActions } from "./views";

export interface TierChartProps {
  readonly board: BoardOut;
  readonly notes: NoteActions;
  readonly position: PositionFilter;
  /** The position's players that the list shows, in its order. */
  readonly players: readonly BoardPlayer[];
  /** A search leaves players out, so no drop is named. */
  readonly searching: boolean;
}

/** What the chart's dots and lines stand for, in words. */
export function chartWords(by: Chart["by"], auction: boolean): string {
  const dots =
    by === "points"
      ? "Dots show projected points."
      : "Dots show value, because projected points don't follow the tiers here.";
  return `${dots} A line shows where his ${auction ? "price" : "usual pick"} would put him.`;
}

export function dropWords(drop: NonNullable<Chart["drop"]>): string {
  return `Biggest drop: after ${drop.after.name}, ${drop.points} point${drop.points === 1 ? "" : "s"}.`;
}

function useChart(props: TierChartProps): { readonly chart: Chart; readonly auction: boolean } {
  const { players, position } = props;
  const kept = useContext(KeptContext);
  const auction = useContext(AuctionContext);
  const by = auction?.prices?.by;
  const chart = useMemo(
    () =>
      chartOf(players, {
        position,
        kept: (p) => kept.has(bareId(p.playerId)),
        priceOf: auction === null ? undefined : (p) => by?.get(bareId(p.playerId))?.price,
      }),
    [players, position, kept, by, auction === null],
  );
  return { chart, auction: auction !== null };
}

function Row(props: {
  readonly row: ChartRow;
  readonly by: Chart["by"];
  readonly about: TierChartProps;
}): JSX.Element {
  const { player, amount, dot, mark, cost } = props.row;
  const { board, notes } = props.about;
  const auction = useContext(AuctionContext);
  const picks = useContext(DraftSpotContext)?.picks;
  // His note is written on his row in the list, so the chart's view does not offer it.
  const facts = { ...boardFacts(player, board, () => undefined, auction, picks), ways: [] };
  const short = shortName(player.name, player.position);
  return (
    <li class="otb-chart-row ot-taps" data-kept={cost === "Kept" ? "true" : undefined}>
      <span class="otb-chart-who">
        <Tap
          player={{ ...player, facts }}
          called={short}
          pic={<span class="otb-chart-name">{short}</span>}
        />
        <span class="otb-chart-club">{player.team}</span>
        {listTag(notes.byId, player.playerId) !== null && (
          <span class="otb-chart-star" title="On my list">
            <StarShape />
            <span class="otb-sr">On my list</span>
          </span>
        )}
      </span>
      <span class="otb-chart-track" aria-hidden="true">
        {mark !== null && <i class="otb-chart-mark" style={{ left: `${mark}%` }} />}
        <i class="otb-chart-dot" style={{ left: `${dot}%` }} />
      </span>
      <span class="otb-chart-amount">
        <CallMark player={player} />
        {amount.toFixed(0)}
        <span class="otb-sr"> {props.by === "points" ? "points" : "value"}</span>
      </span>
      <span class="otb-chart-cost">{cost}</span>
    </li>
  );
}

type Sheet = typeof import("../share/TierSheet").TierSheet;

/** The button that opens the picture's sheet, whose script is fetched at the first press.
 * Not `ShareButton`: sharing that with the League pages would move code into their first load. */
function SavePicture(props: TierData): JSX.Element {
  const [open, setOpen] = useState<{ readonly Sheet: Sheet } | null>(null);
  const [failed, setFailed] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  // Back to the button once the sheet is gone: Safari gives a tapped button no focus.
  useEffect(() => {
    if (wasOpen.current && open === null) button.current?.focus();
    wasOpen.current = open !== null;
  }, [open]);
  const press = (): void => {
    setFailed(false);
    import("../share/TierSheet").then(
      (m) => setOpen({ Sheet: m.TierSheet }),
      () => setFailed(true),
    );
  };
  return (
    <>
      <button ref={button} type="button" class="ot-btn ots-cardshare-open" onClick={press}>
        <Icon name="share" />
        Save as a picture
      </button>
      {failed && (
        <p class="otd-problem" role="alert">
          The picture didn't load. Try again.
        </p>
      )}
      {open !== null && <open.Sheet {...props} onClose={() => setOpen(null)} />}
    </>
  );
}

export function TierChart(props: TierChartProps): JSX.Element {
  const { chart, auction } = useChart(props);
  const { left, more } = chart;
  return (
    <div class="otb-chart">
      {!props.searching && chart.drop !== null && (
        <p class="otb-chart-drop">{withNames(dropWords(chart.drop), [chart.drop.after])}</p>
      )}
      <p class="otb-count">{chartWords(chart.by, auction)}</p>
      {chart.tiers.map((tier) => (
        <div key={tier.number} class="otb-chart-tier" data-shade={tier.number % 2}>
          <h3>Tier {tier.number}</h3>
          <ol>
            {tier.rows.map((row) => (
              <Row key={row.player.playerId} row={row} by={chart.by} about={props} />
            ))}
          </ol>
        </div>
      ))}
      {left > 0 && (
        <p class="otb-count">
          {left} injured {left === 1 ? "player is" : "players are"} left out: no tier.
        </p>
      )}
      {more > 0 && <p class="otb-count">The list has {more} more.</p>}
      {chart.tiers.length > 0 && (
        <SavePicture chart={chart} position={props.position} season={props.board.season} />
      )}
    </div>
  );
}
