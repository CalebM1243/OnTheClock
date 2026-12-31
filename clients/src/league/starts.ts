/** Ways to start the draft, compared (#3230): the ask (`POST /api/v1/practice/starts`) and
 * the words for what comes back. */
import type { Found } from "../board/plan/fill";
import { planKey } from "../board/plan/model";
import type { OpeningOut, OpeningPlayer, OpeningsOut } from "../core/api.gen";
import { call, type Client, type PracticeSettings } from "../practice/load";
import type { LeagueSetup } from "../site/league-setup";

export type Opening = OpeningOut["opening"];

/** A player named as a way to start. */
export interface Named {
  /** Sleeper's id. */
  readonly id: string;
  readonly name: string;
}

export interface Question {
  readonly player: Named | null;
  /** The first pick, already chosen: the second is compared. */
  readonly after: Opening | null;
}

export const FIRST_PICK: Question = { player: null, after: null };

export const questionKey = ({ player, after }: Question): string =>
  `${player?.id ?? ""}|${after ?? ""}`;

export const askStarts = (client: Client, settings: PracticeSettings, asked: Question) =>
  call<OpeningsOut>(client, "/starts", "POST", {
    settings,
    // Named, but another start was chosen: he has no part in its second pick.
    player: asked.after === null || asked.after === "player" ? (asked.player?.id ?? null) : null,
    after: asked.after,
  });

/** Whether a league's starts can be compared: a one-year snake draft in which nobody is
 * kept, the only kind the planner was tested on. The server has the last word. */
export const comparable = (setup: LeagueSetup): boolean =>
  !setup.auction &&
  setup.linear !== true &&
  setup.rookie === undefined &&
  ["", "redraft"].includes(setup.formatName ?? "");

/** Fewer points apart than this say nothing over a season. */
export const SAME = 10;

/** What a start's points say: never more than they can. */
export function verdict(start: OpeningOut, all: readonly OpeningOut[]): string {
  if (start.behind === null) return "Gone by your pick";
  if (start.behind >= SAME) return `${String(start.behind)} points fewer`;
  const close = all.filter((s) => s.behind !== null && s.behind < SAME).length;
  return close > 1 ? "About the same" : "Most points";
}

const POSITIONS = {
  QB: "a quarterback",
  RB: "a running back",
  WR: "a receiver",
  TE: "a tight end",
};

export const opened = (opening: Opening, player: Named | null): string =>
  opening === "player" ? (player?.name ?? "") : POSITIONS[opening];

/** A row's name. */
export const titled = (opening: Opening, player: Named | null): string => {
  const words = opened(opening, player);
  if (opening === "player") return words;
  const bare = words.slice(2);
  return `${bare.charAt(0).toUpperCase()}${bare.slice(1)} first`;
};

export const share = (times: number, of: number): string =>
  `${String(Math.max(1, Math.round((100 * times) / of)))}%`;

/** The players of each round, as My plan takes them. */
export const planOf = (start: OpeningOut): readonly Found[] =>
  start.turns.map((turn) => ({
    round: turn.round,
    players: turn.players.map((p: OpeningPlayer) => ({
      playerId: planKey(p.playerId),
      name: p.name,
      position: p.position,
      team: p.nflTeam,
    })),
  }));
