/** "Find a player", under the row of links of each page in Players: site search limited to
 * players, whose view opens over the page. Looks like a field; the box it opens has the real
 * one (site/Jump.tsx), so that a page carries no search code of its own. */
import type { JSX } from "preact";

import { PlayerOpener, useOpenPlayer } from "../player/Tap";
import { Icon } from "./Icon";
import { openJump } from "./jump-open";

/** No quotes or angle brackets: the build writes it into the page's HTML. */
const FIND_CSS = `
.ots-find { display: flex; align-items: center; gap: var(--ot-space-2); width: 100%; max-width: 420px; min-height: var(--ot-control); margin: 0; padding: 0 var(--ot-space-3); border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); background: var(--ot-surface); color: var(--ot-muted); font: inherit; text-align: left; cursor: pointer; }
.ots-find:hover { color: var(--ot-text); }
.ots-find:focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
@media print { .ots-find { display: none; } }
`;

function Field(): JSX.Element {
  const open = useOpenPlayer();
  const press = ({ currentTarget }: { readonly currentTarget: HTMLElement }): void =>
    openJump((player) => void open?.({ ...player, bySleeperId: true }, currentTarget));
  return (
    <button type="button" class="ots-find" aria-haspopup="dialog" onClick={press}>
      <Icon name="search" size={18} />
      Find a player
    </button>
  );
}

export function FindPlayer(): JSX.Element {
  return (
    <PlayerOpener platform="sleeper" noPeek>
      <style>{FIND_CSS}</style>
      <Field />
    </PlayerOpener>
  );
}
