/** The season recap from the graded card, plus the draft picks and how the league ended.
 * Plain team names throughout: the text is pasted into group chats. */
import type { JSX } from "preact";

import type { TransactionCard } from "../core/api.gen";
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
  const input = recapInput(card, draft, over?.finish ?? null, over);
  return <Recap input={input} you={card.mine ?? over?.finish?.mine?.team} />;
}
