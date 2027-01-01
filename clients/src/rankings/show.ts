/** Everyone, only your players, or only the free ones (issue #2577): the choice, how it
 * stands in the address, and the words around it. No browser globals. */
import type { RankedPlayer } from "../core/api.gen";
import type { Choice, Position, Scoring, Span } from "./load";
import type { Whose } from "./whose";

export type Show = "all" | "mine" | "free";

export const SHOWS: readonly (readonly [Show, string])[] = [
  ["all", "Everyone"],
  ["mine", "Mine"],
  ["free", "Free"],
];

const POSITIONS: Readonly<Record<Position, string>> = {
  four: "player",
  QB: "quarterback",
  RB: "running back",
  WR: "wide receiver",
  TE: "tight end",
  FLEX: "flex player",
  K: "kicker",
  DEF: "team defense",
};
const SPANS: readonly Span[] = ["week", "rest"];
const SCORINGS: readonly Scoring[] = ["ppr", "half", "std"];

/** What an address asks for; anything it doesn't say, or says wrongly, is left out. */
export function asked(search: string): {
  show: Show;
  position?: Position;
  span?: Span;
  scoring?: Scoring;
} {
  const query = new URLSearchParams(search);
  const show = SHOWS.find(([value]) => value === query.get("show"))?.[0] ?? "all";
  const position = query.get("position") ?? "";
  const span = SPANS.find((value) => value === query.get("span"));
  const scoring = SCORINGS.find((value) => value === query.get("scoring"));
  return {
    show,
    ...(Object.hasOwn(POSITIONS, position) ? { position: position as Position } : {}),
    ...(span === undefined ? {} : { span }),
    ...(scoring === undefined ? {} : { scoring }),
  };
}

/** How the page starts with nothing chosen: what was picked, and the league's own scoring. */
export interface Start {
  readonly picked: Choice;
  readonly scoring: Scoring;
}

/** The query for what is on screen, so that Back and a reload find it again. For everyone it
 * says only what differs from the page's ordinary start. */
export function query(show: Show, choice: Choice, start?: Start): string {
  const scoring =
    start === undefined || choice.scoring === start.scoring ? "" : `&scoring=${choice.scoring}`;
  if (show !== "all") {
    return `?show=${show}&position=${choice.position}&span=${choice.span}${scoring}`;
  }
  if (start === undefined) return "";
  const { position, span } = start.picked;
  const words = [
    position === "four" ? "" : `&position=${position}`,
    span === "week" ? "" : `&span=${span}`,
    scoring,
  ].join("");
  return words === "" ? "" : `?${words.slice(1)}`;
}

/** The players the choice leaves. "Free" and "Mine" only ever hold sure marks. */
export function shownOf(
  players: readonly RankedPlayer[],
  show: Show,
  whose: Whose | null,
): readonly RankedPlayer[] {
  if (show === "all" || whose === null) return players;
  const mark = show === "mine" ? "yours" : "free";
  return players.filter((player) => whose(player) === mark);
}

/** Above a filtered list, or in place of an empty one: how far down the list it looked. */
export function amongWords(
  show: "mine" | "free",
  position: Position,
  found: number,
  among: number,
): string {
  if (found > 0) return `${show === "mine" ? "Yours" : "Free"} among the best ${among}.`;
  if (show === "mine") return `None of your players among the best ${among}.`;
  return `No free ${POSITIONS[position]} among the best ${among}.`;
}
