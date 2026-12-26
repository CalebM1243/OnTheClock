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

/** What can never be in a league's season: the commissioner has it switched off, and none was
 * made before the switch (issue #1743). A page about it has nothing to hold. */
export interface NoMoves {
  readonly trades: boolean;
  readonly pickups: boolean;
}

export const SOME_MOVES: NoMoves = { trades: false, pickups: false };

/** That, in a league's format answer. Off alone is not enough: a switch thrown in midseason
 * leaves real history, and an answer that can't say whether any was made hides nothing. */
export function noMovesIn(body: unknown): NoMoves {
  const said = (body ?? {}) as {
    readonly tradesOff?: unknown;
    readonly tradesMade?: unknown;
    readonly addsOff?: unknown;
    readonly addsMade?: unknown;
  };
  return {
    trades: said.tradesOff === true && said.tradesMade === false,
    pickups: said.addsOff === true && said.addsMade === false,
  };
}
