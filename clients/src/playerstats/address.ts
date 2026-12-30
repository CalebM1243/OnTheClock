/** What the stats page shows, to and from the address's query. Pure. */
import { isMeasure } from "./chart-math";
import { isKey, type Dir, type Key } from "./columns";
import type { Per, Position, Scoring } from "./load";

export type Who = "all" | "mine" | "free";

export interface View {
  readonly season: number | null;
  readonly from: number | null;
  readonly to: number | null;
  /** The last four weeks, whichever they are by now. */
  readonly last4: boolean;
  readonly position: Position;
  readonly per: Per;
  /** `null`: "Your league"'s. */
  readonly scoring: Scoring | null;
  readonly sort: Key;
  readonly dir: Dir;
  readonly min: number | null;
  readonly who: Who;
  readonly q: string;
  /** The "More" numbers in place of the basic ones. */
  readonly more: boolean;
  /** The chart in place of the table. */
  readonly chart: boolean;
  /** The chart's numbers across and up (chart.ts `MEASURES`). */
  readonly x: string;
  readonly y: string;
  /** Every dot, not only the best at each position. */
  readonly all: boolean;
  /** Draw where my players stood last season. */
  readonly vs: boolean;
  /** A player to open the table at (from his player view). */
  readonly player: string | null;
}

export const START: View = {
  season: null,
  from: null,
  to: null,
  last4: false,
  position: "all",
  per: "total",
  scoring: null,
  sort: "points",
  dir: "down",
  min: null,
  who: "all",
  q: "",
  more: false,
  chart: false,
  x: "targets",
  y: "points",
  all: false,
  vs: false,
  player: null,
};

const oneOf = <T extends string>(options: readonly T[], word: string | null): T | undefined =>
  options.find((option) => option === word);

function number(word: string | null, least: number, most: number): number | null {
  if (word === null || word.trim() === "") return null;
  const value = Number(word);
  return Number.isFinite(value) && value >= least && value <= most ? value : null;
}

const whole = (word: string | null, least: number, most: number): number | null => {
  const value = number(word, least, most);
  return value !== null && Number.isInteger(value) ? value : null;
};

/** The chart's words of an address. */
function chartOf(got: URLSearchParams): Pick<View, "chart" | "x" | "y" | "all" | "vs"> {
  const measure = (word: string | null, start: string): string =>
    word !== null && isMeasure(word) ? word : start;
  return {
    chart: got.get("chart") === "1",
    x: measure(got.get("x"), START.x),
    y: measure(got.get("y"), START.y),
    all: got.get("all") === "1",
    vs: got.get("vs") === "1",
  };
}

/** The view an address asks for; a word it can't read is left at its start. */
export function viewOf(search: string): View {
  const got = new URLSearchParams(search);
  const sort = got.get("sort") ?? "";
  return {
    season: whole(got.get("season"), 1999, 2100),
    from: whole(got.get("from"), 1, 18),
    to: whole(got.get("to"), 1, 18),
    last4: got.get("last4") === "1",
    position: oneOf(["QB", "RB", "WR", "TE", "FLEX"], got.get("position")) ?? START.position,
    per: oneOf(["game"], got.get("per")) ?? START.per,
    scoring: oneOf<Scoring>(["ppr", "half", "std"], got.get("scoring")) ?? null,
    sort: isKey(sort) ? sort : START.sort,
    dir: oneOf(["up"], got.get("dir")) ?? START.dir,
    min: number(got.get("min"), -1000, 100_000),
    who: oneOf(["mine", "free"], got.get("who")) ?? START.who,
    q: (got.get("q") ?? "").slice(0, 60),
    more: got.get("more") === "1",
    ...chartOf(got),
    player: got.get("player")?.slice(0, 60) ?? null,
  };
}

/** The query for a view, "" at the start; what is as it starts is left out. */
export function queryOf(view: View): string {
  const asked = new URLSearchParams();
  for (const key of Object.keys(START) as (keyof View)[]) {
    const value = view[key];
    if (value === START[key] || value === null) continue;
    asked.set(key, value === true ? "1" : String(value));
  }
  const text = asked.toString();
  return text === "" ? "" : `?${text}`;
}
