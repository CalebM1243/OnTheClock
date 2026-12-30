/** "Your plan" during an auction on the website (#3002), in place of a snake's card. The
 * person's own plan: it is not our advice and changes none of it. */
import type { JSX } from "preact";

import { TapName } from "../../player/Tap";
import { loadSetup } from "../../site/league-setup";
import { bidsNow, type BidSpot } from "./bids";
import { draftKey } from "./model";
import { PLAN_NOW_CSS } from "./now.styles";
import type { PlanNowProps } from "./PlanNow";
import { useFold } from "./use-fold";
import { useMoney } from "./use-money";

export const PLAN_BIDS_CSS = `${PLAN_NOW_CSS}
.otc-main > .otc-bids { max-height: none; }
.otc-bids-top { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 0 var(--ot-space-3); }
.otc-bids .otc-bids-stand { margin: 0; font-size: var(--ot-text-sm); font-weight: 600; }
/* A window on the plan: the advice above it keeps its room. */
.otc-bids-list { max-height: min(18vh, 10rem); overflow-y: auto; overscroll-behavior: contain; padding-left: var(--ot-space-2); margin-left: calc(-1 * var(--ot-space-2)); }
/* On a short screen two spots show: the bid advice above needs the rest. */
@media (max-height: 800px) { .otc-bids-list { max-height: 3.9rem; } }
.otc-bids ul { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 15em), 1fr)); gap: 0 var(--ot-space-4); }
.otc-bids li { display: grid; grid-template-columns: 5.5em 2.75em minmax(0, 1fr); gap: var(--ot-space-2); align-items: baseline; padding: var(--ot-space-1) 0; border-top: 1px solid var(--ot-line); font-size: var(--ot-text-sm); }
.otc-bids li > b { font-variant-numeric: tabular-nums; }
.otc-bids li > span:last-child { display: flex; flex-wrap: wrap; gap: 0 var(--ot-space-3); min-width: 0; overflow-wrap: anywhere; }
.otc-bids .otc-bids-open { margin-top: var(--ot-space-2); padding-top: var(--ot-space-2); border-top: 1px solid var(--ot-line); font-size: var(--ot-text-sm); color: var(--ot-muted); }
.otc-bids s, .otc-bids small { color: var(--ot-muted); }
.otc-bids [data-up] { font-weight: 700; }
.otc-bids [data-up] small { color: inherit; }
.otc-bids li:has([data-up]) { box-shadow: inset 3px 0 0 var(--ot-accent-mark); margin-left: calc(-1 * var(--ot-space-2)); padding-left: var(--ot-space-2); }
`;

export function PlanBids(
  props: Omit<PlanNowProps, "teams"> & {
    /** The player up for bids. */
    readonly up: string | null;
  },
): JSX.Element | null {
  const { server, storage, snapshot, slot, up } = props;
  const key = draftKey(snapshot.context, loadSetup(storage).source);
  const { saved } = useMoney(server, key, storage);
  const [folded, fold] = useFold(storage, true);
  const now = snapshot.status === "complete" ? null : bidsNow(saved, snapshot, slot, up);
  if (now === null) return null;
  const { rows, open } = inRows(now.spots);
  // Folded, the spot of the player up for bids still shows: it is what the plan is for now.
  const onHim = rows.find((at) => at.players.some((p) => p.up));
  return (
    <section class="otc-card otc-plan otc-bids" aria-label="Your plan">
      <div class="otc-bids-top">
        <button type="button" class="otc-plan-fold" aria-expanded={!folded} onClick={fold}>
          Your plan
        </button>
        <p class="otc-bids-stand">{now.stand}</p>
      </div>
      {folded && onHim !== undefined && (
        <ul>
          <Spot at={onHim} />
        </ul>
      )}
      {!folded && (
        <div class="otc-bids-list" role="group" aria-label="Your roster spots" tabIndex={0}>
          <ul>
            {rows.map((spot) => (
              <Spot key={spot.spot.id} at={spot} />
            ))}
          </ul>
          {open.length > 0 && (
            <p class="otc-bids-open">Nobody planned: {open.map(openWords).join(", ")}.</p>
          )}
        </div>
      )}
    </section>
  );
}

/** The spot of the player up for bids first, then the open ones with someone planned, then the
 * filled ones; `open`: those with nobody. */
export function inRows(spots: readonly BidSpot[]): {
  readonly rows: readonly BidSpot[];
  readonly open: readonly BidSpot[];
} {
  const place = (at: BidSpot): number =>
    at.yours !== null ? 2 : at.players.some((p) => p.up) ? 0 : 1;
  const isOpen = (at: BidSpot): boolean => at.yours === null && at.players.length === 0;
  return {
    rows: spots.filter((at) => !isOpen(at)).sort((a, b) => place(a) - place(b)),
    open: spots.filter(isOpen),
  };
}

const openWords = ({ spot, dollars }: BidSpot): string =>
  dollars === null ? spot.label : `${spot.label} $${dollars}`;

function Spot({ at }: { readonly at: BidSpot }): JSX.Element {
  const { spot, dollars, yours, players } = at;
  if (yours !== null)
    return (
      <li data-yours="">
        <span>{spot.label}</span>
        <b>${yours.paid}</b>
        <span>
          <span>
            Yours: {yours.name}
            {dollars !== null && <small> planned ${dollars}</small>}
          </span>
        </span>
      </li>
    );
  return (
    <li>
      <span>{spot.label}</span>
      <b>{dollars === null ? "" : `$${dollars}`}</b>
      <span>
        {players.map(({ player, sold, up }) => (
          <span key={player.playerId} data-up={up ? "" : undefined}>
            {sold === null ? (
              <TapName player={player}>{player.name}</TapName>
            ) : (
              <s>{player.name}</s>
            )}
            {sold !== null && <small> ${sold}</small>}
            {up && <small> up for bids</small>}
          </span>
        ))}
      </span>
    </li>
  );
}
