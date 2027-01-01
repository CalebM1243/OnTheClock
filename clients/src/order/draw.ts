/**
 * The draw of a league's draft order (issue #2068): names, balls, and a fair pick without
 * repeats. Pure; the numbers come from a source the tests can fix.
 */
import { cleanName } from "../share/canvas";

export const MIN_TEAMS = 4;
export const MAX_TEAMS = 32;
export const MAX_BALLS = 999;
export const MAX_NAME = 40;

/** A whole number from 0 up to, not including, 2 to the 32. */
export type Source = () => number;

const RANGE = 2 ** 32;

export const secureSource: Source = () => crypto.getRandomValues(new Uint32Array(1))[0] ?? 0;

/** A whole number below `n`, each as likely: a number past the last whole multiple of `n`
 * is drawn again. */
export function below(n: number, source: Source): number {
  const limit = RANGE - (RANGE % n);
  let drawn = source();
  while (drawn >= limit) drawn = source();
  return drawn % n;
}

/** The order as places in `balls`, first pick first. Teams with balls are drawn before
 * teams with none; among those with none (or when all have none) everyone is equal. */
export function draw(balls: readonly number[], source: Source = secureSource): number[] {
  const all = balls.map((_, i) => i);
  const order: number[] = [];
  for (const group of [
    all.filter((i) => (balls[i] ?? 0) > 0),
    all.filter((i) => !((balls[i] ?? 0) > 0)),
  ]) {
    while (group.length > 0) {
      order.push(...group.splice(ticket(group, balls, source), 1));
    }
  }
  return order;
}

/** Which of `group` the next ball belongs to. */
function ticket(group: readonly number[], balls: readonly number[], source: Source): number {
  const weights = group.map((i) => Math.max(balls[i] ?? 0, 0) || 1);
  let left = below(
    weights.reduce((sum, w) => sum + w, 0),
    source,
  );
  return weights.findIndex((w) => (left -= w) < 0);
}

/** Each team's chance of the first pick, 0 to 1. */
export function firstOdds(balls: readonly number[]): number[] {
  const total = balls.reduce((sum, b) => sum + b, 0);
  return balls.map((b) => (total === 0 ? 1 / balls.length : b / total));
}

export function percentText(share: number): string {
  const percent = share * 100;
  if (percent > 0 && percent < 0.1) return "under 0.1%";
  return `${Number(percent.toFixed(1))}%`;
}

export const cleanTeam = (name: string): string => cleanName(name).slice(0, MAX_NAME).trim();

/** A pasted list: one team a line or between commas, without numbers and bullets. */
export function parseList(text: string): string[] {
  return text
    .split(/[\n\r,;\t]+/)
    .map((line) => cleanTeam(line.replace(/^\s*(?:(?:#?\d{1,2}[.):]|[-*•–·▪◦])(?:\s+|$))+/, "")))
    .filter((name) => name !== "");
}

/** Names as they are shown: two teams of one name are numbered. */
export function labelled(names: readonly string[]): string[] {
  const count = new Map<string, number>();
  for (const name of names) count.set(name, (count.get(name) ?? 0) + 1);
  const seen = new Map<string, number>();
  return names.map((name) => {
    if (count.get(name) === 1) return name;
    seen.set(name, (seen.get(name) ?? 0) + 1);
    return `${name} (${seen.get(name)})`;
  });
}
