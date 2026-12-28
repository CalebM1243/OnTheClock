/** The season recap from the graded card, plus the draft picks and how the league ended.
 * Plain team names throughout: the text is pasted into group chats. */
import type { JSX } from "preact";

import type { TransactionCard } from "../core/api.gen";
import { AwardsLine } from "./AwardsLine";
import { useRecapDraft } from "./DraftVsReality";
import type { LeagueFetch, Platform } from "./load";
import { Recap } from "./Recap";
import { recapInput } from "./recap-input";
import { useSeasonEnd } from "../season/end";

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
  const ended = useSeasonEnd({
    serverUrl,
    fetch,
    token,
    platform,
    leagueId,
    username: username ?? "",
    card,
  });
  const over = ended?.kind === "over" ? ended : null;
  const finish = over?.finish ?? null;
  return (
    <>
      <Recap input={recapInput(card, draft, finish, over)} you={card.mine ?? finish?.mine?.team} />
      <AwardsLine {...{ serverUrl, fetch, token, platform, leagueId, username }} />
      {/* Only once the league has finished, and only where drafts can be read (#2149). */}
      {platform === "sleeper" && finish !== null && (
        <p class="otr-best">
          <a class="ot-btn" href="/app/hindsight/">
            Your best possible draft
          </a>
        </p>
      )}
    </>
  );
}
