/** The order and marks of a playoff week's games (issue #2498): the title game first in its
 * week, then your own, the rest of the title race, and the games of teams already out. */
import type { GameTextOut, StoryGameOut, WeekStory } from "../core/api.gen";
import { roundTitle } from "./playoff-week";

/** The bracket's name for a marked game, for the words `playoff-week.ts` uses. */
const ROUNDS: Readonly<Partial<Record<string, string>>> = {
  final: "final",
  semifinal: "semifinals",
  quarterfinal: "quarterfinals",
};

/** "Title game", "Semifinal", "Quarterfinal"; `null` for any other game. */
export function raceMark(game: StoryGameOut | undefined): string | null {
  const round = ROUNDS[game?.titleRace ?? ""];
  return round === undefined ? null : roundTitle(round);
}

export interface Ordered {
  readonly lead: GameTextOut | undefined;
  readonly others: readonly GameTextOut[];
  /** Under "Teams already out"; empty in a week the bracket says nothing of. */
  readonly out: readonly GameTextOut[];
}

export function orderGames(story: WeekStory): Ordered {
  const texts = story.recap.games;
  const mark = (text: GameTextOut): string | null | undefined => story.games[text.game]?.titleRace;
  const isOwn = (text: GameTextOut): boolean => {
    const game = story.games[text.game];
    return game !== undefined && [game.first.team, game.second.team].includes(story.mine ?? -1);
  };
  const rank = (text: GameTextOut): number => {
    if (mark(text) === "final") return 0;
    if (isOwn(text)) return 1;
    return mark(text) === "out" ? 3 : 2;
  };
  // A stable sort: games of one rank stay as the recap has them.
  const [lead, ...rest] = [...texts].sort((a, b) => rank(a) - rank(b));
  return {
    lead,
    others: rest.filter((text) => rank(text) < 3),
    out: rest.filter((text) => rank(text) === 3),
  };
}
