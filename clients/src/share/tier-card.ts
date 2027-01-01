/** The picture of a position's tier chart (issue #2115): up to 40 players in two columns,
 * their tiers as two shades with the number written. No league or team names of the person. */
import type { Chart, ChartRow } from "../board/tier-chart";
import { shortName } from "../core/short-name";
import {
  background,
  box,
  cleanName,
  COLOR,
  fitted,
  foot,
  light,
  MARGIN,
  put,
  WIDTH,
  type Card,
  type Ctx,
} from "./canvas";

export interface TierData {
  readonly chart: Chart;
  readonly position: string;
  readonly season: string | null;
}

const ROWS_EACH = 20;
const ROW = 44;
const TOP = 262;
const GAP = 40;
const COLUMN = (WIDTH - 2 * MARGIN - GAP) / 2;

interface Placed {
  readonly row: ChartRow;
  readonly tier: number;
  readonly first: boolean;
}

function placed(chart: Chart): readonly Placed[] {
  return chart.tiers.flatMap((tier) =>
    tier.rows.map((row, i) => ({ row, tier: tier.number, first: i === 0 })),
  );
}

function line(x: Ctx, at: Placed, left: number, top: number): void {
  const { row, tier, first } = at;
  if (tier % 2 === 1) box(x, [left, top, COLUMN, ROW], 0, COLOR.raised);
  const base = top + 31;
  if (first) put(x, String(tier), 30, left + 10, base, COLOR.gold);
  const name = cleanName(shortName(row.player.name, row.player.position));
  fitted(x, name, left + 48, base, COLOR.text, { max: 32, min: 24, width: 200 });
  const track = left + 262;
  box(x, [track, top + 21, 100, 2], 1, COLOR.line);
  if (row.mark !== null) box(x, [track + row.mark - 2, top + 10, 4, 24], 2, COLOR.soft);
  box(x, [track + row.dot - 8, top + 14, 16, 16], 8, COLOR.amber);
  // A number the person's own call made is never shown as ours (#3111).
  if (row.player.call !== undefined) put(x, "◆", 20, left + COLUMN - 84, base - 2, COLOR.gold);
  put(x, row.amount.toFixed(0), 30, left + COLUMN - 8, base, COLOR.soft, {
    align: "right",
    weight: 600,
  });
}

export function tierCard(data: TierData): Card {
  const { chart, position } = data;
  const title = `${position} tiers`;
  const what = chart.by === "points" ? "projected points" : "value";
  const rows = placed(chart).slice(0, 2 * ROWS_EACH);
  return {
    alt: `${title}: ${rows.length} players by ${what}, in ${chart.tiers.length} tiers.`,
    fileName: `handcuff-${position.toLowerCase()}-tiers.png`,
    draw: (x) => {
      background(x);
      light(x, { strength: 0.14 });
      put(x, title, 92, MARGIN, 150, COLOR.text);
      const season = data.season === null ? "" : `${data.season} · `;
      put(x, `${season}${what}`, 40, MARGIN, 208, COLOR.muted, { weight: 600 });
      if (rows.some((at) => at.row.player.call !== undefined))
        put(x, "◆ my own call, not a projection", 28, WIDTH - MARGIN, 208, COLOR.gold, {
          align: "right",
          weight: 600,
        });
      rows.forEach((at, i) => {
        const column = Math.floor(i / ROWS_EACH);
        line(x, at, MARGIN + column * (COLUMN + GAP), TOP + (i % ROWS_EACH) * ROW);
      });
      foot(x);
    },
  };
}
