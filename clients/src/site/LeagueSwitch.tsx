/** Two or more leagues: their names in the "Your league" row, one tap to go to another. */
import type { JSX } from "preact";

import { chooseLeague } from "./league-link";
import type { PartProps } from "./LeagueBar";
import { namedLeague } from "./named-league";
import { setupKey } from "./setups";
import { switchEntries, type Entry } from "./switch-entries";

/** More than this and names side by side don't fit a phone: a menu. */
const SIDE_BY_SIDE = 3;

const STYLES = `.ots-switch { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); margin: var(--ot-space-1) 0; }
.ots-switch button { flex: 1 1 calc(96 * var(--ot-u)); min-width: 0; min-height: var(--ot-control); display: grid; align-content: center; gap: 2px; padding: var(--ot-space-1) var(--ot-space-2); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); background: none; color: var(--ot-text); font: inherit; font-size: var(--ot-text-sm); white-space: normal; overflow-wrap: anywhere; cursor: pointer; }
.ots-switch button[aria-pressed="true"] { border-color: var(--ot-accent); box-shadow: inset 0 0 0 1px var(--ot-accent); font-weight: 700; }
.ots-switch small { font-size: var(--ot-text-xs); font-weight: 400; color: var(--ot-muted); }
.ots-switch select { width: 100%; min-height: var(--ot-control); }`;

const SITES = { sleeper: "Sleeper", espn: "ESPN", yahoo: "Yahoo" } as const;

function under(entry: Entry): string {
  if (entry.source.kind === "typed") return "typed, no league";
  const day =
    entry.start === null
      ? ""
      : new Date(entry.start).toLocaleDateString("en-US", { month: "short", day: "numeric" });
  return day === "" ? SITES[entry.source.kind] : `${SITES[entry.source.kind]} · ${day}`;
}

export function LeagueSwitch(
  props: Pick<PartProps, "setup" | "storage" | "say" | "onChange"> & {
    /** Without "My own rules", for a page that only marks a league's players. */
    readonly leaguesOnly?: boolean;
  },
): JSX.Element | null {
  const { setup, storage } = props;
  const all = switchEntries(storage, setup);
  const entries = props.leaguesOnly ? all.filter((e) => e.source.kind !== "typed") : all;
  if (entries.length === 0) return null;
  const active = setupKey(setup.source);
  const name = (entry: Entry): string =>
    entry.source.kind === "typed" ? "My own rules" : namedLeague(entry.source, storage);
  const pick = (key: string): void => {
    const entry = entries.find((e) => e.key === key);
    if (entry === undefined || key === active) return;
    props.say("");
    props.onChange(chooseLeague(storage, entry.source));
  };
  return (
    <div class="ots-switch" role="group" aria-label="Which league">
      <style>{STYLES}</style>
      {entries.length > SIDE_BY_SIDE ? (
        <select
          aria-label="Which league"
          value={active}
          onChange={(event) => pick(event.currentTarget.value)}
        >
          {entries.map((e) => (
            <option key={e.key} value={e.key}>
              {`${name(e)} (${under(e)})`}
            </option>
          ))}
        </select>
      ) : (
        entries.map((e) => (
          <button
            key={e.key}
            type="button"
            aria-pressed={e.key === active}
            onClick={() => pick(e.key)}
          >
            <span>{name(e)}</span>
            <small>{under(e)}</small>
          </button>
        ))
      )}
    </div>
  );
}
