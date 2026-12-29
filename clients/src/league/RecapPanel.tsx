/** The season recap from the graded card, plus the draft picks and how the league ended.
 * Plain team names throughout: the text is pasted into group chats. */
import type { JSX } from "preact";

import type { TransactionCard } from "../core/api.gen";
import { AwardsLine } from "./AwardsLine";
import { useRecapDraft } from "./DraftVsReality";
import type { LeagueFetch, Platform } from "./load";
import { Recap } from "./Recap";
import { recapInput } from "./recap-input";
import { useSeasonEnd, type Ended } from "../season/end";
import { bestDraft } from "../site/links-to";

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
      <Recap
        input={recapInput(card, draft, finish, over)}
        you={card.mine ?? finish?.mine?.team}
        heading={headingFor(ended, card.weeksGraded)}
      />
      <AwardsLine {...{ serverUrl, fetch, token, platform, leagueId, username }} />
      {/* Only once the league has finished, and only where drafts can be read (#2149). */}
      <p class="otr-best">
        <a class="ot-btn" href="/app/yearbook/">
          {over === null ? "The book so far" : "The season's yearbook"}
        </a>
      </p>
      {finish !== null && (
        <BestDraft platform={platform} leagueId={leagueId} season={card.season} />
      )}
    </>
  );
}

/** Until it is known whether the season is over, the heading claims neither. */
function headingFor(ended: Ended | null, week: number): string {
  if (ended?.kind === "over") return "The season's awards";
  return ended?.kind === "not-over" ? `Awards so far, after week ${week}` : "Awards";
}

/** The way to the draft as it could have gone: ESPN's needs the season to name it. */
function BestDraft(props: {
  readonly platform: Platform;
  readonly leagueId: string;
  readonly season: number | undefined;
}): JSX.Element | null {
  const { platform, leagueId, season } = props;
  if (platform === "yahoo" || (platform === "espn" && season === undefined)) return null;
  const espn = platform === "espn" && season !== undefined ? { leagueId, season } : undefined;
  return (
    <p class="otr-best">
      <a class="ot-btn" href={bestDraft(espn)}>
        Your best possible draft
      </a>
    </p>
  );
}
