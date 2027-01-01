/** On the draft page, the person's notes on the teams that pick before them (#3047), with
 * the advice. Where the column of teams is on screen it says them already. */
import type { JSX } from "preact";
import { useContext } from "preact/hooks";

import type { PanelView } from "../core/view";
import { MateSaidContext } from "../ui/mate-said";
import { beforeYou } from "../ui/Rails";

export const BEFORE_YOU_CSS = `
.otc-mate-said { margin: 4px 0 0; font-size: var(--ot-text-sm); line-height: 1.35; overflow-wrap: anywhere; }
.otc-mate-said b { margin-right: 2px; }
.otc-card.otc-mates { gap: 4px; padding: 12px 16px; }
.otc-mates h2, .otc-mates p { margin: 0; font-size: var(--ot-text-sm); }
.otc-mates h2 { font-weight: 700; }
.otc-mates p { line-height: 1.35; overflow-wrap: anywhere; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; overflow: hidden; }
`;

/** The next to pick only, so the players stay in view; Opponents has every note whole. */
const SHOWN = 2;

export function MatesBeforeYou({ view }: { readonly view: PanelView }): JSX.Element | null {
  const said = useContext(MateSaidContext);
  const { opponents } = view;
  if (view.me === null) return null;
  const teams = opponents.rows.filter(
    (row) => (row.beforeMe || row.onTheClock) && said.has(row.managerId),
  );
  if (teams.length === 0) return null;
  const all = opponents.rows.filter((row) => row.beforeMe || row.onTheClock).length;
  return (
    <section class="otc-card otc-mates" aria-label="Your notes on the teams before you">
      <h2>{beforeYou(all, opponents.notStarted, opponents.onMyTurn === "twice")}</h2>
      {teams.slice(0, SHOWN).map((row) => (
        <p key={row.managerId}>
          <b>{row.name}</b> {said.get(row.managerId)}
        </p>
      ))}
    </section>
  );
}
