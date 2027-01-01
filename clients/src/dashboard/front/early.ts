/**
 * What a visitor did on the front page before its code was here. The page is drawn in its
 * HTML, so on a phone's connection the box can be typed in, and its button pressed, seconds
 * before anything listens. The boot guard (public/boot-guard.js) marks what was pressed;
 * this reads the marks and the box, just before the app replaces that first drawing.
 */
export interface Early {
  /** What stood in the username box ("" for nothing). */
  readonly typed: string;
  /** What was pressed: the box's button (or Enter in it), or the sample league's. */
  readonly pressed: "name" | "sample" | null;
  /** The cursor was in the box: it goes back there. */
  readonly focused: boolean;
}

export const NOTHING_EARLY: Early = { typed: "", pressed: null, focused: false };

export function takeEarly(host: ParentNode): Early {
  const first = host.querySelector("[data-boot]");
  const field = first?.querySelector<HTMLInputElement>("#otf-peek-name");
  if (first === null || !field) return NOTHING_EARLY;
  const pressed = (what: string): boolean => first.querySelector(`${what}[data-pressed]`) !== null;
  return {
    typed: field.value.slice(0, 80),
    pressed: pressed(".otf-peek-sample") ? "sample" : pressed(".otf-peek-row *") ? "name" : null,
    focused: field.ownerDocument.activeElement === field,
  };
}
