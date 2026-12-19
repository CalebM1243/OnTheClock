/** Team names for the league page's bar charts, cut by estimated width rather than by
 * character count, so "WWWW..." fits its column as well as "iiii..." does. */

/** Rough width of a character in ems for the page's sans-serif font, erring wide. */
export function charEms(c: string): number {
  if ((c.codePointAt(0) ?? 0) > 0x2000 && c !== "…") return 1.25; // emoji and symbols
  if ("WMmw@%".includes(c)) return 0.95;
  if ("ijlI.,:;'|! ".includes(c)) return 0.34;
  if ("frt()[]-".includes(c)) return 0.42;
  if (c >= "A" && c <= "Z") return 0.72;
  if (c >= "0" && c <= "9") return 0.6;
  return 0.58;
}

export function textEms(text: string): number {
  let sum = 0;
  for (const c of text) sum += charEms(c);
  return sum;
}

/** Labels are 12 px; estimate at 13 so a wider fallback font still fits. */
export const NAME_FONT_PX = 13;

/** `name` cut with "…" to fit `room` px of label (the full name stays in the tooltip
 * or table). */
export function fitName(name: string, room: number): string {
  const ems = room / NAME_FONT_PX;
  if (textEms(name) <= ems) return name;
  let cut = "";
  for (const c of name) {
    if (textEms(cut + c) + charEms("…") > ems) break;
    cut += c;
  }
  return `${cut.trimEnd()}…`;
}
