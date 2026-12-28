/** Everyone, only your players, or only the free ones (issue #2577): the choice, how it
 * stands in the address, and the words around it. No browser globals. */
import type { RankedPlayer } from "../core/api.gen";
import type { Choice, Position, Span } from "./load";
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

/** What an address asks for; anything it doesn't say, or says wrongly, is left out. */
export function asked(search: string): { show: Show; position?: Position; span?: Span } {
  const query = new URLSearchParams(search);
  const show = SHOWS.find(([value]) => value === query.get("show"))?.[0] ?? "all";
  const position = query.get("position") ?? "";
  const span = SPANS.find((value) => value === query.get("span"));
  return {
    show,
    ...(Object.hasOwn(POSITIONS, position) ? { position: position as Position } : {}),
    ...(span === undefined ? {} : { span }),
  };
}

/** The query for what is on screen, so that Back and a reload find it again. */
export function query(show: Show, choice: Choice): string {
  if (show === "all") return "";
  return `?show=${show}&position=${choice.position}&span=${choice.span}`;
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
