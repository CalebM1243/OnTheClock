/**
 * "See also", at the foot of a page of its own: the two or three pages that go with it
 * (`related` in its `page.json`, or a League page's own file). It also notes the page as opened, for Everything's
 * "Opened lately".
 */
import type { JSX } from "preact";
import { useEffect } from "preact/hooks";

import { noteOpened } from "../everything/opened";
import { isSeasonOn, timeOf } from "../league/kickoff";
import { browserStore } from "./browser-store";
import { addressOf } from "./page-address";
import { EVERYTHING } from "./page-everything-rows";
import { LEAGUE_RELATED } from "./league-related-rows";
import { RELATED } from "./page-related-rows";
import type { LeagueLinks } from "./see-also-slot";
import { SIGNED_IN_NOTE } from "./signed-in-note";

const CSS = `
.ot-see { flex: 0 0 100%; grid-column: 1 / -1; width: 100%; display: flex; flex-wrap: wrap; justify-content: center; align-items: center; gap: var(--ot-space-2); padding: var(--ot-space-3) 0; font-size: var(--ot-text-sm); color: var(--ot-muted); }
.ot-see :is(a, button) { box-sizing: content-box; display: inline-flex; align-items: center; min-height: 40px; padding: 0 var(--ot-space-3); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); color: var(--ot-text-2); text-decoration: none; }
.ot-see button { background: transparent; font: inherit; cursor: pointer; }
.ot-see :is(a, button):hover { color: var(--ot-text); border-color: var(--ot-line-strong); }
@media print { .ot-see { display: none; } }
`;

/** What the League page's own tabs offer while games are played: the page that answers the
 * next question someone has there. The pages under More say it in their own files. */
const IN_SEASON: Readonly<Record<string, readonly string[]>> = {
  week: ["/app/sunday-plan/", "/app/today/", "/app/injuries/"],
  lineup: ["/app/start/", "/app/injuries/", "/app/outlook/"],
  waivers: ["/app/streamers/", "/app/roles/", "/app/rankings/"],
  trade: ["/app/rankings/", "/app/schedule/", "/app/roles/"],
  more: ["/app/career/", "/app/record/", "/app/start/"],
};
/** The same tabs once there is no lineup to set. */
const OUT_OF_SEASON = ["/app/season/", "/app/yearbook/", "/app/career/"];
const DRAFT_TIME = ["/app/scouting/", "/app/handcuffs/", "/app/career/"];

function leagueRelated(view: string, now: number, over: boolean): readonly string[] | undefined {
  const own = LEAGUE_RELATED[view];
  if (own !== undefined || !Object.hasOwn(IN_SEASON, view)) return own;
  // A league can be over while others still play (issue #3175).
  if (isSeasonOn(now) && !over) return IN_SEASON[view];
  return timeOf(now) === "august" ? DRAFT_TIME : OUT_OF_SEASON;
}

interface Offer {
  /** An address, or a League page's id. */
  readonly to: string;
  readonly label: string;
}

/** The pages `address` offers, on the League page those of the `view` that is open. A League
 * page is left out where this league doesn't have it. The front page offers none to someone
 * signed in. */
function offered(address: string, view?: string, league?: LeagueLinks): readonly Offer[] {
  if (address === "/app/" && browserStore()?.getItem(SIGNED_IN_NOTE)) return [];
  const usual = RELATED.find(([href]) => href === address)?.[2] ?? [];
  const related =
    (view === undefined ? undefined : leagueRelated(view, Date.now(), league?.over === true)) ??
    usual;
  return related.flatMap((to) => {
    const label = to.startsWith("/")
      ? RELATED.find(([other]) => other === to)?.[1]
      : league?.label(to);
    return label === undefined || label === null ? [] : [{ to, label }];
  });
}

export function SeeAlso(props: {
  readonly address: string;
  /** The League page's open tab or page. */
  readonly view?: string | undefined;
  readonly league?: LeagueLinks | undefined;
}): JSX.Element | null {
  const { address, view, league } = props;
  // Not from `ENTRIES`: that brings all of site search along with every page.
  const listed = EVERYTHING.some(([folder]) => addressOf(folder) === address);
  useEffect(() => {
    // Not the front page: it is one tap away anyway, and a first visit there keeps nothing.
    if (listed && address !== "/app/") noteOpened(browserStore(), address);
  }, [listed, address]);
  const others = offered(address, view, league);
  if (others.length === 0) return null;
  return (
    <nav class="ot-see" aria-label="See also">
      <style>{CSS}</style>
      <span>See also</span>
      {others.map((e) =>
        e.to.startsWith("/") ? (
          <a key={e.to} href={e.to}>
            {e.label}
          </a>
        ) : (
          <button key={e.to} type="button" onClick={() => league?.open(e.to)}>
            {e.label}
          </button>
        ),
      )}
    </nav>
  );
}
