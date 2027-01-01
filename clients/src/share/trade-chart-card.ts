/** The trade chart's picture (issue #2237): the trade being weighed, or else the chart's
 * top ten. The numbers are Handcuff's and the card says so. */
import type { ChartPlayer } from "../core/api.gen";
import {
  APP_NAME,
  background,
  cleanName,
  COLOR,
  fitted,
  foot,
  MARGIN,
  put,
  WIDTH,
  type Card,
  type Ctx,
} from "./canvas";
import { missingWords, total } from "../tradechart/load";

/** A player on a side: `value` is `null` when he isn't on the chart. */
export interface Weighed {
  readonly playerId: string;
  readonly name: string;
  readonly value: number | null;
}

export interface TradeChartData {
  readonly give: readonly Weighed[];
  readonly get: readonly Weighed[];
  readonly players: readonly ChartPlayer[];
  /** "the 8 weeks left". */
  readonly weeks: string;
}

interface Block {
  readonly title: string;
  readonly players: readonly Weighed[];
  readonly sum: number | null;
  readonly missing: number;
}

const WIDE = WIDTH - 2 * MARGIN;
const TOP = 10;
const ROW = 66;

function blocks(data: TradeChartData): Block[] {
  if (data.give.length + data.get.length === 0) {
    return [{ title: "The top ten", players: data.players.slice(0, TOP), sum: null, missing: 0 }];
  }
  const side = (title: string, players: readonly Weighed[]): Block => ({
    title,
    players,
    ...total(players.map((p) => p.value)),
  });
  return [side("Give", data.give), side("Get", data.get)];
}

function drawBlock(x: Ctx, block: Block, top: number): number {
  put(x, block.title, 52, MARGIN, top, COLOR.amber);
  if (block.sum !== null) {
    put(x, String(block.sum), 64, WIDTH - MARGIN, top, COLOR.amber, { align: "right" });
  }
  let at = top;
  for (const p of block.players) {
    at += ROW;
    const name = { max: 52, min: 34, width: WIDE - 120, weight: 600 } as const;
    fitted(x, cleanName(p.name), MARGIN, at, COLOR.text, name);
    put(x, String(p.value ?? "–"), 52, WIDTH - MARGIN, at, COLOR.text, { align: "right" });
  }
  if (block.missing > 0) {
    at += ROW;
    put(x, `– not on the chart, so not in the total`, 34, MARGIN, at, COLOR.muted, { weight: 600 });
  }
  return at + 96;
}

function altOf(data: TradeChartData): string {
  const said = blocks(data).map((block) => {
    const worth = (p: Weighed): string => String(p.value ?? "not on the chart");
    const names = block.players.map((p) => `${cleanName(p.name)} ${worth(p)}`).join(", ");
    const sum = block.sum === null ? "" : `, total ${block.sum}${missingWords(block.missing)}`;
    return `${block.title}: ${names || "nobody"}${sum}.`;
  });
  return `${APP_NAME} trade values, for ${data.weeks}. ${said.join(" ")}`;
}

export function tradeChartCard(data: TradeChartData): Card {
  return {
    alt: altOf(data),
    fileName: "handcuff-trade-chart.png",
    draw: (x) => {
      background(x, COLOR.surface);
      put(x, "Trade values", 92, MARGIN, 150, COLOR.text);
      put(x, `For ${data.weeks}. 100 is the best.`, 40, MARGIN, 214, COLOR.muted, {
        weight: 600,
      });
      let top = 320;
      for (const block of blocks(data)) top = drawBlock(x, block, top);
      foot(x);
    },
  };
}
