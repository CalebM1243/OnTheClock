/** The drawn order as one picture for a group chat. */
import {
  background,
  box,
  COLOR,
  fitted,
  foot,
  MARGIN,
  put,
  WIDTH,
  type Card,
  type Ctx,
} from "../share/canvas";
import type { Drawn } from "./keep";
import { drawnAt, kindOf, orderText, timesDrawn } from "./words";

const TOP = 300;
const BOTTOM = 1160;
/** More teams than this stand in two columns. */
const ONE_COLUMN = 12;

function rows(x: Ctx, names: readonly string[]): void {
  const columns = names.length > ONE_COLUMN ? 2 : 1;
  const perColumn = Math.ceil(names.length / columns);
  const height = Math.min(84, (BOTTOM - TOP) / perColumn);
  const width = (WIDTH - 2 * MARGIN - (columns - 1) * 24) / columns;
  const size = Math.min(52, height - 12);
  names.forEach((name, i) => {
    const left = MARGIN + Math.floor(i / perColumn) * (width + 24);
    const top = TOP + (i % perColumn) * height;
    const base = top + height / 2 + size / 3;
    box(x, [left, top, width, height - 6], 12, COLOR.raised);
    put(x, String(i + 1), size, left + 64, base, COLOR.amber, { align: "right" });
    fitted(x, name, left + 84, base, COLOR.text, { max: size, min: 24, width: width - 104 });
  });
}

export function orderCard(drawn: Drawn): Card {
  return {
    alt: orderText(drawn),
    fileName: "draft-order.png",
    draw: (x) => {
      background(x);
      put(x, "Draft order", 120, MARGIN, 160, COLOR.text);
      put(x, `Drawn ${drawnAt(drawn.at)}`, 40, MARGIN, 220, COLOR.soft, { weight: 600 });
      put(x, `${kindOf(drawn)} · ${timesDrawn(drawn.count)}`, 40, MARGIN, 270, COLOR.gold);
      rows(x, drawn.names);
      foot(x);
    },
  };
}
