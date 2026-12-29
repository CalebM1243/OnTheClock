/** "What if": the season with best lineups, yours alone or everyone's (issue #2303). */
import type { JSX } from "preact";
import { useMemo, useState } from "preact/hooks";

import type { TransactionCard } from "../core/api.gen";
import { More } from "./More";
import { Standings } from "./WhatIf";
import { lineupFinding, lineupsOf, type Flip, type Whose } from "./whatif-lineups";

const CHOICES = [
  ["mine", "Only my lineups"],
  ["all", "Everyone's"],
] as const;

const WORD = { W: "a win", L: "a loss", T: "a tie" } as const;

function Flips({ flips }: { readonly flips: readonly Flip[] }): JSX.Element | null {
  if (flips.length === 0) return null;
  return (
    <ul class="otw-flips">
      {flips.map((f) => (
        <li key={f.week}>
          <strong>Week {f.week}</strong> becomes {WORD[f.result]}: you scored {f.scored.toFixed(1)},
          your best was {f.best.toFixed(1)}, against {f.against.toFixed(1)}.
        </li>
      ))}
    </ul>
  );
}

export function WhatIfLineups({ card }: { readonly card: TransactionCard }): JSX.Element | null {
  const known = card.mine !== undefined;
  const [chosen, setWhose] = useState<Whose>("mine");
  const whose = known ? chosen : "all";
  const found = useMemo(() => lineupsOf(card, whose), [card, whose]);
  if (found === null) return null;
  return (
    <div class="otl-page" data-cols="">
      <section class="ots-card otl-leadcard otl-wide" aria-labelledby="otl-lineups-title">
        <h2 id="otl-lineups-title" data-page-heading>
          What if the best lineup had played?
        </h2>
        {known && (
          <div class="ot-seg otw-views" role="group" aria-label="Whose lineups">
            {CHOICES.map(([value, words]) => (
              <button
                key={value}
                type="button"
                aria-pressed={value === whose}
                onClick={() => setWhose(value)}
              >
                {words}
              </button>
            ))}
          </div>
        )}
        <div role="status">
          <p class="otw-finding">{lineupFinding(card, found, whose)}</p>
        </div>
      </section>
      {found.flips.length > 0 && (
        <section class="ots-card otw-weeks" aria-labelledby="otl-lineups-weeks-title">
          <h2 id="otl-lineups-weeks-title">Your weeks that change</h2>
          <Flips flips={found.flips} />
        </section>
      )}
      <section
        class={found.flips.length > 0 ? "ots-card otw-both" : "ots-card otl-wide"}
        aria-labelledby="otl-lineups-table-title"
      >
        <h2 id="otl-lineups-table-title">The standings, both ways</h2>
        <Standings
          whatif={found.season}
          names={card.teamNames}
          now={found.now}
          real={found.real}
          other="Best"
        />
        <More label="How this works">
          <p class="otl-note">
            A team's best lineup is the one that would have scored most from its roster that week.
            It is hindsight: nobody could have known. Regular season only.
          </p>
        </More>
      </section>
    </div>
  );
}
