/** How a league is played: head to head with lineups to set, guillotine, or best ball, where
 * the site counts the highest scores by itself. "settled" is a best ball league with no
 * pickups and no trades either: there is nothing to be alerted about (issue #1568). */
export type Play = "usual" | "guillotine" | "best" | "settled";

/** That, in a league's format answer. */
export function playIn(body: unknown): Play {
  const said = (body ?? {}) as {
    readonly guillotine?: unknown;
    readonly bestBall?: unknown;
    readonly nothingToDecide?: unknown;
  };
  if (said.guillotine === true) return "guillotine";
  if (said.bestBall !== true) return "usual";
  return said.nothingToDecide === true ? "settled" : "best";
}
