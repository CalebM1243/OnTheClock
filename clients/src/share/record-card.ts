/** One record of the league as a picture (issue #2202). */
import type { MarkOut, RecordBookOut } from "../core/api.gen";
import { against, KINDS, nameThen, when } from "../league/record-words";
import {
  APP_NAME,
  background,
  cleanName,
  COLOR,
  fitted,
  foot,
  light,
  MARGIN,
  put,
  WIDTH,
  type Card,
} from "./canvas";

export function recordCard(book: RecordBookOut, key: string, mark: MarkOut): Card {
  const kind = KINDS[key];
  const title = kind?.title ?? "League record";
  const value = kind?.value(mark.value) ?? String(mark.value);
  const team = cleanName(nameThen({ ...book, myTeam: null }, mark.team, mark.season));
  const said = cleanName(against({ ...book, myTeam: null }, mark));
  const lines = [team, said, when(mark)].filter((line) => line !== "");
  return {
    alt: `${APP_NAME} record card. ${title}: ${value}. ${lines.join(". ")}`,
    fileName: "handcuff-record.png",
    draw: (x) => {
      const wide = { max: 150, min: 72, width: WIDTH - 2 * MARGIN };
      background(x, COLOR.surface);
      light(x, { strength: 0.34 });
      put(x, "League record", 56, MARGIN, 142, COLOR.amber);
      fitted(x, title, MARGIN, 300, COLOR.text, { ...wide, max: 76, min: 44 });
      fitted(x, value, MARGIN, 540, COLOR.amber, wide);
      lines.forEach((line, i) => {
        const size = { ...wide, max: i === 0 ? 72 : 48, min: 34 };
        fitted(x, line, MARGIN, 720 + 90 * i, i === 0 ? COLOR.text : COLOR.muted, size);
      });
      foot(x);
    },
  };
}
