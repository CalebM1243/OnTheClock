/** The season recap from the graded card, plus the draft picks and how the league ended.
 * Plain team names throughout: the text is pasted into group chats. */
import type { JSX } from "preact";

import type { TransactionCard } from "../core/api.gen";
import { AwardsLine } from "./AwardsLine";
import { useRecapDraft } from "./DraftVsReality";
import type { LeagueFetch, Platform } from "./load";
import { Loading } from "./Loading";
import { Recap } from "./Recap";
import { RecapEnd } from "./RecapEnd";
import { recapInput } from "./recap-input";
import { useSeasonEnd } from "../season/end";
import type { TabProps } from "./types";

export function RecapPanel(props: {
  readonly card: TransactionCard;
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username?: string | undefined;
  readonly page?: Pick<TabProps, "onOpenTab"> | undefined;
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
  // Which page it is waits for the answer: the finished one has another top.
  if (ended === null) return <Loading shape="rows">Reading how the season ended…</Loading>;
  const awards = <AwardsLine {...{ serverUrl, fetch, token, platform, leagueId, username }} />;
  if (ended.kind === "over") {
    const { finish } = ended;
    return (
      <RecapEnd
        input={recapInput(card, draft, finish, ended)}
        you={card.mine ?? finish?.mine?.team}
        {...{ platform, leagueId }}
        onOpenTab={props.page?.onOpenTab}
      >
        {awards}
      </RecapEnd>
    );
  }
  return (
    <>
      <Recap
        input={recapInput(card, draft, null, null)}
        you={card.mine}
        heading={
          ended.kind === "not-over" ? `Awards so far, after week ${card.weeksGraded}` : "Awards"
        }
      />
      {awards}
      <p class="otr-best">
        <a class="ot-btn" href="/app/yearbook/">
          The book so far
        </a>
      </p>
    </>
  );
}
