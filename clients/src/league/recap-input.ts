/** What the recap is worked out from, put together from the graded card, the draft report
 * and how the league ended. The season's cards (../season) read the same. */
import type { TransactionCard } from "../core/api.gen";
import type { Finish } from "./finish";
import { teamLabel } from "./names";
import type { RecapInput, SeasonEnd } from "./recap-text";

export function recapInput(
  card: TransactionCard,
  draft: RecapInput["draft"],
  finish: Finish | null,
  ended: SeasonEnd | null,
): RecapInput {
  const label = (team: number): string => teamLabel(card.teamNames, team);
  return {
    transactions: card,
    teamName: label,
    ...(draft === undefined ? {} : { draft }),
    finish,
    ended,
    records: card.luck?.teams ?? [],
    ...(card.season === undefined ? {} : { season: card.season }),
    bench: (card.regret?.teams ?? []).map((t) => ({
      team: label(t.team),
      teamNo: t.team,
      pointsLeft: t.regret,
      winsCost: t.winsLost,
    })),
    luck: (card.luck?.teams ?? []).map((t) => ({
      team: label(t.team),
      teamNo: t.team,
      wins: t.wins,
      expectedWins: t.expectedWins,
    })),
  };
}
