/** "Since your pick" on the live draft's Board tab: every pick the room made while the
 * person waited, latest first, with what stands out said in words (`core/since.ts`). */
import type { JSX } from "preact";

import { gapWords, runWords, type Since, type SincePick } from "../core/since";
import { Player } from "../ui/Panel";

export const SINCE_CSS = `
.otd-board-switch { flex: none; margin: 0 0 8px; }
.otd-board-switch .otc-seg-btn { height: 36px; }
@media (pointer: coarse) { .otd-board-switch .otc-seg-btn { height: 44px; } }
.otd-since-sum { margin: 4px 4px 10px; display: flex; flex-wrap: wrap; align-items: center; gap: 6px 8px; font-size: var(--ot-text-sm); color: var(--muted); }
.otd-since-run { flex-basis: 100%; margin: 0; font-size: var(--ot-text-base); font-weight: 650; color: var(--text); }
.otd-since-list { list-style: none; margin: 0; padding: 0; }
.otd-since-row { display: grid; grid-template-columns: calc(22px + 14 * var(--otc-u)) minmax(0, 1fr) auto; gap: 0 10px; align-items: center; min-height: 60px; padding: 9px 4px; border-top: 1px solid var(--line-soft); }
.otd-since-no { font-size: var(--ot-text-sm); font-weight: 600; color: var(--muted); font-variant-numeric: tabular-nums; }
.otd-since-gap { font-size: var(--ot-text-sm); font-weight: 700; text-align: right; white-space: nowrap; }
.otd-since-gap[data-kind="early"] { color: var(--mid); }
.otd-since-gap[data-kind="late"] { color: var(--good); }
.otd-since-usual { display: block; font-weight: 500; color: var(--muted); }
`;

function Row({ pick }: { readonly pick: SincePick }): JSX.Element {
  return (
    <li class="otd-since-row">
      <span class="otd-since-no">{pick.label}</span>
      <Player
        name={pick.name}
        position={pick.position}
        team={pick.nflTeam}
        playerId={pick.key}
        sub={pick.by}
        tagBelow
      />
      {pick.gap === null ? null : (
        <span class="otd-since-gap" data-kind={pick.gap.kind}>
          {gapWords(pick.gap)}
          {pick.usual === null ? null : (
            <span class="otd-since-usual">Avg pick {Math.round(pick.usual)}</span>
          )}
        </span>
      )}
    </li>
  );
}

export function SinceList({ since }: { readonly since: Since }): JSX.Element {
  const heading = since.sincePick ? "Since your pick" : "Picks so far";
  return (
    <>
      <div class="otd-since-sum">
        {since.run === null ? null : <p class="otd-since-run">{runWords(since.run)}</p>}
        <span>
          {since.picks.length} {since.picks.length === 1 ? "pick" : "picks"}
        </span>
        <span class="otc-chips">
          {since.counts.map(([position, count]) => (
            <span class="otc-chip" key={position}>
              {position}
              <b>{count}</b>
            </span>
          ))}
        </span>
      </div>
      <ol class="otd-since-list" aria-label={heading} reversed>
        {since.picks.map((pick) => (
          <Row key={pick.pickNo} pick={pick} />
        ))}
      </ol>
    </>
  );
}
