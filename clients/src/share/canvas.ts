/**
 * What every share card is drawn with (issue #1179): one size, one dark set of colors in
 * both color modes, one font, and names that always stay inside the margins. A card is
 * words, rounded boxes and a line on a canvas, made in the browser. Nothing here asks the
 * network for anything but the two font files the page already ships.
 */
import type { ShareCard } from "../core/reports";
export const WIDTH = 1080;
export const HEIGHT = 1350;
export const MARGIN = 80;

export const COLOR = {
  bg: "#1a1210",
  raised: "#33251f",
  line: "#5e473a",
  text: "#f8f1e6",
  soft: "#e4d8c8",
  muted: "#c0ae9b",
  amber: "#ffb224",
  ink: "#1f1204",
  rival: "#f6f1e6",
  /** A card on the page, where a picture's light fades to. */
  surface: "#261b17",
  /** Amber words on dark, as on the pages. */
  gold: "#ffd27a",
  /** The champion card's light. */
  amberLight: "#ffd27a",
} as const;

export const FONT = '"Barlow Condensed", "Arial Narrow", sans-serif';
export const FONT_WAIT_MS = 3000;

export type Ctx = CanvasRenderingContext2D;

export interface TextStyle {
  readonly align?: CanvasTextAlign;
  readonly weight?: 600 | 700;
}

export const fontOf = (px: number, weight: 600 | 700 = 700): string => `${weight} ${px}px ${FONT}`;

let fontSource: (() => Promise<void>) | null = null;

/** Where the font comes from on a page that doesn't declare it: the extension's panel
 * sits on another site, whose rules may block font addresses, so it hands over bytes. */
export function setFontSource(source: (() => Promise<void>) | null): void {
  fontSource = source;
}

/** Load the headline font before drawing; after three seconds, draw with the fallback. */
export async function loadFonts(fonts: FontFaceSet | undefined = document.fonts): Promise<void> {
  if (fonts?.load === undefined) return;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const waited = new Promise<void>((done) => {
    timer = setTimeout(done, FONT_WAIT_MS);
  });
  const loaded = (fontSource?.() ?? Promise.resolve())
    .then(() => Promise.all([fonts.load(fontOf(100, 600)), fonts.load(fontOf(100, 700))]))
    .catch(() => undefined);
  await Promise.race([loaded, waited]);
  clearTimeout(timer);
}

/** A name other people typed, as one plain line: no line breaks, control or direction
 * marks. The joiner inside an emoji stays. */
export function cleanName(name: string): string {
  return name
    .replace(/[\p{Cc}\u2028\u2029]+/gu, " ")
    .replace(/[\u061c\u200b\u200e\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

/** Whole characters as a reader sees them, so an emoji is never cut in half. */
function graphemes(text: string): string[] {
  if (typeof Intl.Segmenter !== "function") return Array.from(text);
  return Array.from(new Intl.Segmenter("en").segment(text), (part) => part.segment);
}

/** The biggest size from `max` down to `min` at which `text` fits `width`; at `min` it is
 * cut with an ellipsis. */
export function fit(
  x: Ctx,
  text: string,
  max: number,
  min: number,
  width: number,
  weight: 600 | 700 = 700,
): readonly [string, number] {
  for (let px = max; px >= min; px -= 2) {
    x.font = fontOf(px, weight);
    if (x.measureText(text).width <= width) return [text, px];
  }
  x.font = fontOf(min, weight);
  const parts = graphemes(text);
  const cut = (): string => `${parts.join("").trimEnd()}…`;
  while (parts.length > 1 && x.measureText(cut()).width > width) parts.pop();
  return [cut(), min];
}

/** A name on one line when it fits at `min` or bigger, else broken between words onto
 * two. A second line that is still too long is cut by :func:`fit` when it is drawn. */
export function twoLines(x: Ctx, text: string, min: number, width: number): readonly string[] {
  x.font = fontOf(min);
  if (x.measureText(text).width <= width) return [text];
  const words = text.split(" ");
  let at = 1;
  while (at < words.length && x.measureText(words.slice(0, at + 1).join(" ")).width <= width) {
    at += 1;
  }
  const rest = words.slice(at).join(" ");
  return rest === "" ? [text] : [words.slice(0, at).join(" "), rest];
}

export function put(
  x: Ctx,
  text: string,
  px: number,
  left: number,
  base: number,
  color: string,
  style: TextStyle = {},
): void {
  x.font = fontOf(px, style.weight ?? 700);
  x.fillStyle = color;
  x.textAlign = style.align ?? "left";
  x.fillText(text, left, base);
}

export interface Fit extends TextStyle {
  readonly max: number;
  readonly min: number;
  readonly width: number;
}

/** :func:`put` at the size :func:`fit` picks. */
export function fitted(
  x: Ctx,
  text: string,
  left: number,
  base: number,
  color: string,
  how: Fit,
): void {
  const [shown, px] = fit(x, text, how.max, how.min, how.width, how.weight);
  put(x, shown, px, left, base, color, how);
}

function box(x: Ctx, rect: readonly [number, number, number, number], r: number, color: string) {
  x.fillStyle = color;
  x.beginPath();
  x.roundRect(...rect, r);
  x.fill();
}

export { box };

export interface MarkColors {
  readonly a: string;
  readonly b: string;
  readonly bg: string;
}

function lens(x: Ctx, [l, r, hi, lo]: readonly number[], color: string): void {
  x.fillStyle = color;
  x.beginPath();
  x.moveTo(l ?? 0, 48);
  x.quadraticCurveTo(48, hi ?? 0, r ?? 0, 48);
  x.quadraticCurveTo(48, lo ?? 0, l ?? 0, 48);
  x.fill();
}

/** The approved mark (handcuff-mark.svg) as paths, `size` wide. */
function mark(x: Ctx, left: number, top: number, size: number, colors: MarkColors): void {
  x.save();
  x.translate(left, top);
  x.scale(size / 72, size / 72);
  x.translate(-12, -12);
  box(x, [17, 16, 17, 64], 8.5, colors.a);
  box(x, [62, 16, 17, 64], 8.5, colors.b);
  lens(x, [24, 72, 21, 75], colors.bg);
  lens(x, [29.5, 66.5, 26, 70], colors.a);
  x.strokeStyle = colors.bg;
  x.lineWidth = 2.6;
  x.lineCap = "round";
  x.beginPath();
  x.moveTo(41, 48);
  x.lineTo(55, 48);
  for (const at of [44, 52]) {
    x.moveTo(at, 44);
    x.lineTo(at, 52);
  }
  x.stroke();
  x.restore();
}

export const APP_NAME = "Handcuff";
export const TAGLINE = "Fantasy football helper";

export function background(
  x: Ctx,
  color: string = COLOR.bg,
  [width, height]: readonly [number, number] = [WIDTH, HEIGHT],
): void {
  x.clearRect(0, 0, width, height);
  x.fillStyle = color;
  x.fillRect(0, 0, width, height);
  x.textBaseline = "alphabetic";
}

export interface Light {
  /** The lamp's color, `#rrggbb`. */
  readonly color?: string;
  /** How strong it is in the corner, 0 to 1. */
  readonly strength: number;
  /** Two beams across the card, for a win. */
  readonly rays?: boolean;
}

const alpha = (color: string, a: number): string =>
  `${color}${Math.round(a * 255)
    .toString(16)
    .padStart(2, "0")}`;

/** The pages' lit card: light from the top left corner over what is already there. */
export function light(x: Ctx, how: Light): void {
  const color = how.color ?? COLOR.amber;
  const lamp = x.createRadialGradient(0, 0, 0, 0, 0, HEIGHT);
  lamp.addColorStop(0, alpha(color, how.strength));
  lamp.addColorStop(0.75, alpha(color, 0));
  x.fillStyle = lamp;
  x.fillRect(0, 0, WIDTH, HEIGHT);
  // Older iPhones have no such gradient; they get the light without the beams.
  if (!how.rays || typeof x.createConicGradient !== "function") return;
  const beams = x.createConicGradient(0, 0, 0);
  const off = alpha(color, 0);
  for (const [from, to] of [
    [30, 37],
    [49, 60],
  ] as const) {
    const on = alpha(color, how.strength / 4);
    beams.addColorStop(from / 360, off);
    beams.addColorStop((from + 1) / 360, on);
    beams.addColorStop(to / 360, on);
    beams.addColorStop((to + 1) / 360, off);
  }
  x.fillStyle = beams;
  x.fillRect(0, 0, WIDTH, HEIGHT);
}

/** The mark, the name and what it is. `onAmber`: the champion card, in one color. */
export function foot(
  x: Ctx,
  onAmber = false,
  [width, height]: readonly [number, number] = [WIDTH, HEIGHT],
): void {
  const ink = onAmber ? COLOR.ink : COLOR.text;
  const colors = onAmber
    ? { a: COLOR.ink, b: COLOR.ink, bg: COLOR.amber }
    : { a: COLOR.amber, b: COLOR.rival, bg: COLOR.surface };
  mark(x, MARGIN - 6, height - 150, 84, colors);
  put(x, APP_NAME, 62, MARGIN + 92, height - 88, ink);
  put(x, TAGLINE, 40, width - MARGIN, height - 90, onAmber ? COLOR.ink : COLOR.muted, {
    align: "right",
    weight: 600,
  });
}

/** One card, ready to draw: what the preview says in words and the fixed file name. */
export interface Card {
  readonly alt: string;
  readonly fileName: string;
  /** Which card this is, to count how often it is shared (#1182); none: not counted. */
  readonly kind?: ShareCard;
  /** Its size where it isn't the usual one; past what a phone holds it is drawn smaller. */
  readonly size?: readonly [number, number];
  readonly draw: (x: Ctx) => void;
}

/** Under what a phone's canvas can hold (about 16.7 million points on an iPhone). */
export const MOST_PIXELS = 15_000_000;

/** How much smaller a card of this size is drawn than it asks (1: as asked). */
export const fitScale = (width: number, height: number): number =>
  Math.min(1, Math.sqrt(MOST_PIXELS / (width * height)));
