/** The picture of a matchup preview (issue #2201): its headline and sentences. Only what the
 * other manager may read: no lineup changes, no waiver plans. */
import {
  APP_NAME,
  background,
  cleanName,
  COLOR,
  fitted,
  fontOf,
  foot,
  MARGIN,
  put,
  WIDTH,
  type Card,
  type Ctx,
} from "./canvas";

export interface PreviewData {
  readonly week: number;
  readonly headline: string;
  readonly sentences: readonly string[];
  /** After "Week 9" at the top; "preview" when left out. */
  readonly title?: string;
}

const WIDE = WIDTH - 2 * MARGIN;
const PX = 44;
const LINE = 58;
/** The lowest a line of text may stand, above the foot. */
const LAST = 1140;

/** `text` broken between words into lines no wider than the card. */
export function wrap(x: Ctx, text: string): string[] {
  x.font = fontOf(PX, 600);
  const lines: string[] = [];
  for (const word of text.split(" ")) {
    const joined = lines.length === 0 ? word : `${lines[lines.length - 1]} ${word}`;
    if (lines.length > 0 && x.measureText(joined).width <= WIDE) lines[lines.length - 1] = joined;
    else lines.push(word);
  }
  return lines;
}

export function drawPreview(x: Ctx, data: PreviewData): void {
  background(x, COLOR.surface);
  put(x, `Week ${data.week} ${data.title ?? "preview"}`, 56, MARGIN, 160, COLOR.muted);
  const big = { max: 110, min: 56, width: WIDE };
  fitted(x, cleanName(data.headline), MARGIN, 290, COLOR.text, big);
  let at = 400;
  for (const sentence of data.sentences) {
    const lines = wrap(x, cleanName(sentence));
    // A sentence is drawn whole or not at all.
    if (at + (lines.length - 1) * LINE > LAST) break;
    for (const line of lines) {
      put(x, line, PX, MARGIN, at, COLOR.text, { weight: 600 });
      at += LINE;
    }
    at += 22;
  }
  foot(x);
}

export function previewCard(data: PreviewData): Card {
  return {
    alt: `${APP_NAME} ${data.title ?? "preview"} card. Week ${data.week}. ${data.headline}. ${data.sentences.join(" ")}`,
    fileName: "handcuff-preview.png",
    draw: (x) => drawPreview(x, data),
  };
}
