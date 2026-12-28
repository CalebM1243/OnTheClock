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

export interface TradeChartData {
  readonly give: readonly ChartPlayer[];
  readonly get: readonly ChartPlayer[];
  readonly players: readonly ChartPlayer[];
  /** "the 8 weeks left". */
  readonly weeks: string;
}

interface Block {
  readonly title: string;
  readonly players: readonly ChartPlayer[];
  readonly sum: number | null;
}

const WIDE = WIDTH - 2 * MARGIN;
const TOP = 10;
const ROW = 66;

function blocks(data: TradeChartData): Block[] {
  if (data.give.length + data.get.length === 0) {
    return [{ title: "The top ten", players: data.players.slice(0, TOP), sum: null }];
  }
  const side = (title: string, players: readonly ChartPlayer[]): Block => ({
    title,
    players,
    sum: players.reduce((all, p) => all + p.value, 0),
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
    put(x, String(p.value), 52, WIDTH - MARGIN, at, COLOR.text, { align: "right" });
  }
  return at + 96;
}

function altOf(data: TradeChartData): string {
  const said = blocks(data).map((block) => {
    const names = block.players.map((p) => `${cleanName(p.name)} ${p.value}`).join(", ");
    const sum = block.sum === null ? "" : `, total ${block.sum}`;
    return `${block.title}: ${names || "nobody"}${sum}.`;
  });
  return `${APP_NAME} trade chart, for ${data.weeks}. ${said.join(" ")}`;
}

export function tradeChartCard(data: TradeChartData): Card {
  return {
    alt: altOf(data),
    fileName: "handcuff-trade-chart.png",
    draw: (x) => {
      background(x, COLOR.surface);
      put(x, "Trade chart", 92, MARGIN, 150, COLOR.text);
      put(x, `For ${data.weeks}. 100 is the best.`, 40, MARGIN, 214, COLOR.muted, {
        weight: 600,
      });
      let top = 320;
      for (const block of blocks(data)) top = drawBlock(x, block, top);
      foot(x);
    },
  };
}
