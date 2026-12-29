/**
 * What became of your own waiver claims in the last run (issue #1715, Sleeper): one closed
 * line on This week, under the score card. The server says which claims are
 * certain and until when it is news (waivers/claims.py); here are the words.
 */
import type { JSX } from "preact";
import { Tap, TapName } from "../player/Tap";

import type { ClaimResultOut, ClaimResultsOut } from "../core/api.gen";
import { Icon } from "../site/Icon";
import { PlayerMeta } from "../ui/PlayerMeta";

/** "Claims: you got 1 of 2." */
export function claimsLine(claims: readonly ClaimResultOut[]): string {
  const [first] = claims;
  const won = claims.filter((claim) => claim.won).length;
  if (first !== undefined && claims.length === 1) {
    return `Claims: you ${first.won ? "got" : "didn't get"} ${first.player.name}.`;
  }
  return `Claims: you got ${won === 0 ? "none" : won} of ${claims.length}.`;
}

/** "Wan'Dale Robinson, $11", or who got him instead and for how much. */
export function claimText({ player, won, bid, winner, winnerBid }: ClaimResultOut): string {
  if (won) return bid === null ? player.name : `${player.name}, $${bid}`;
  const paid = winnerBid === null ? "" : ` for $${winnerBid}`;
  const mine = bid === null ? "" : ` (you bid $${bid})`;
  return `${player.name} went to ${winner ?? "another team"}${paid}${mine}`;
}

function Row(props: { readonly claim: ClaimResultOut }): JSX.Element {
  const { claim } = props;
  return (
    <li class="otl-over-row ot-taps">
      <span class="otl-avatar">
        <Tap player={claim.player} />
      </span>
      <span class="otl-over-words">
        <strong>{claimText(claim)}</strong>
        <PlayerMeta player={claim.player} />
        {claim.dropped !== null && (
          <span class="otl-note">
            Dropped <TapName player={claim.dropped} />
          </span>
        )}
      </span>
    </li>
  );
}

export function ClaimsLine(props: {
  readonly results: ClaimResultsOut | null | undefined;
  readonly now: number;
}): JSX.Element | null {
  const { results, now } = props;
  if (!results || !(now < Date.parse(results.until))) return null;
  return (
    <details class="ots-card otl-claims">
      <summary>{claimsLine(results.claims)}</summary>
      <ul class="otl-over-list">
        {results.claims.map((claim) => (
          <Row key={claim.player.playerId} claim={claim} />
        ))}
      </ul>
      <a class="otl-claims-all" href="#waiver-results">
        The whole league's claims
        <Icon name="chevron-right" size={16} />
      </a>
    </details>
  );
}
