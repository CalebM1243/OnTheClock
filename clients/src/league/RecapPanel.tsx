/** The season recap from the graded card, plus the draft picks and how the league ended.
 * Plain team names throughout: the text is pasted into group chats. */
import type { JSX } from "preact";

import type { TransactionCard } from "../core/api.gen";
import { AwardsLine } from "./AwardsLine";
import { useRecapDraft } from "./DraftVsReality";
import { useFinish } from "./finish";
import type { LeagueFetch, Platform } from "./load";
import { teamLabel } from "./names";
import { Recap } from "./Recap";
import type { RecapInput } from "./recap-text";

export function RecapPanel(props: {
  readonly card: TransactionCard;
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username?: string | undefined;
}): JSX.Element {
  const { card, serverUrl, fetch, token, platform, leagueId, username } = props;
  const draft = useRecapDraft(fetch, serverUrl, token, platform, leagueId, true);
  const finish = useFinish({
    serverUrl,
    fetch,
    token,
    platform,
    leagueId,
    username: username ?? "",
  });
  return (
    <>
      <Recap input={recapInput(card, draft, finish)} you={card.mine ?? finish?.mine?.team} />
      <AwardsLine {...{ serverUrl, fetch, token, platform, leagueId, username }} />
      {/* Only once the league has finished, and only where drafts can be read (#2149). */}
      {platform === "sleeper" && finish !== null && finish !== undefined && (
        <p class="otr-best">
          <a class="ot-btn" href="/app/hindsight/">
            Your best possible draft
          </a>
        </p>
      )}
    </>
  );
}

function recapInput(
  card: TransactionCard,
  draft: RecapInput["draft"],
  finish: RecapInput["finish"],
): RecapInput {
  const label = (team: number): string => teamLabel(card.teamNames, team);
  return {
    transactions: card,
    teamName: label,
    ...(draft === undefined ? {} : { draft }),
    finish: finish ?? null,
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
