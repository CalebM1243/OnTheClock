/** The one line under the title of a page beside League that marks a league's players: which
 * league, and with two or more, the chip that goes to another. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";
import type { FunctionComponent } from "preact";

import type { TextStore } from "../dashboard/remembered";
import { Icon } from "./Icon";
import { loadSetupWithLeague } from "./league-link";
import type { LeagueSwitch } from "./LeagueSwitch";
import { namedLeague } from "./named-league";
import { switchEntries } from "./switch-entries";

const CSS = `.ots-leagueline { display: grid; align-content: center; justify-items: start; min-height: var(--ot-control); gap: var(--ot-space-2); margin: 0 0 var(--ot-space-3); }
.ots-leagueline p { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ots-leagueline p a { display: inline-block; line-height: var(--ot-control); }
.ots-leagueline > button { display: inline-flex; align-items: center; gap: var(--ot-space-2); min-height: var(--ot-control); padding: 0 var(--ot-space-3); border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-pill); background: var(--ot-raised); color: var(--ot-text); font: inherit; font-size: var(--ot-text-sm); font-weight: 700; cursor: pointer; }
.ots-leagueline .ots-switch { width: 100%; }`;

/** The line's place on the first screen, before the browser's league is known. */
export function LeagueLineSpace(): JSX.Element {
  return (
    <div class="ots-leagueline" aria-hidden="true">
      <style>{CSS}</style>
    </div>
  );
}

type Switch = FunctionComponent<Parameters<typeof LeagueSwitch>[0]>;

/** The names to switch between, whose script comes when the chip is first opened. */
function useSwitch(open: boolean): Switch | null {
  const [Part, setPart] = useState<Switch | null>(null);
  useEffect(() => {
    if (open)
      void import("./LeagueSwitch").then(
        (module) => setPart(() => module.LeagueSwitch),
        () => undefined,
      );
  }, [open]);
  return Part;
}

export function LeagueLine(props: {
  readonly storage: TextStore;
  /** What happens once another league is chosen: the page loads again. */
  readonly onSwitched?: () => void;
}): JSX.Element | null {
  const { storage } = props;
  const [open, setOpen] = useState(false);
  const Names = useSwitch(open);
  const setup = loadSetupWithLeague(storage);
  // The row is kept with no league too: the first screen holds its place before it is known.
  if (setup.source.kind === "typed")
    return (
      <div class="ots-leagueline">
        <style>{CSS}</style>
        <p>
          No league chosen. <a href="/app/league/">Choose one</a>
        </p>
      </div>
    );
  const name = namedLeague(setup.source, storage);
  const others = switchEntries(storage, setup).filter((e) => e.source.kind !== "typed");
  return (
    <div class="ots-leagueline">
      <style>{CSS}</style>
      {others.length < 2 ? (
        <p>For {name}</p>
      ) : (
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
          {name}
          <Icon name="chevron-down" />
        </button>
      )}
      {open && Names !== null && (
        <Names
          setup={setup}
          storage={storage}
          say={() => undefined}
          onChange={props.onSwitched ?? (() => location.reload())}
          leaguesOnly
        />
      )}
    </div>
  );
}
