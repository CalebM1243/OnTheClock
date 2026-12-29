/** The person's notes on their leaguemates as the cheat sheet's last page (#3047): only
 * when they switch it on, for this visit, and never in the kept or saved copies. */
import { createContext, type ComponentChildren, type JSX } from "preact";
import { useContext, useState } from "preact/hooks";

import type { MateNote } from "../core/api.gen";
import { mateLeague, type MateServer } from "../mates/load";
import { useMates } from "../mates/use-mates";
import { saidWords } from "../mates/words";
import type { LeagueSetup } from "../site/league-setup";

interface OnSheet {
  readonly leagueId: string | null;
  readonly notes: readonly MateNote[];
  readonly on: boolean;
  readonly turn: (on: boolean) => void;
}

const SheetMatesContext = createContext<OnSheet>({
  leagueId: null,
  notes: [],
  on: false,
  turn: () => undefined,
});

export function SheetMates(props: {
  readonly server: MateServer;
  readonly source: LeagueSetup["source"];
  readonly children: ComponentChildren;
}): JSX.Element {
  const { source } = props;
  const leagueId = source.kind === "typed" ? null : source.id;
  const { notes } = useMates(props.server, mateLeague(source.kind, leagueId));
  const [on, turn] = useState(false);
  const value = { leagueId, notes: [...(notes?.values() ?? [])], on, turn };
  return <SheetMatesContext.Provider value={value}>{props.children}</SheetMatesContext.Provider>;
}

/** The notes for a sheet: none on the sheet of a draft in another league. */
function useOnSheet(sheetLeague: string | null): OnSheet | null {
  const mates = useContext(SheetMatesContext);
  if (mates.notes.length === 0) return null;
  return sheetLeague !== null && sheetLeague !== mates.leagueId ? null : mates;
}

export function MatesSwitch(props: { readonly league: string | null }): JSX.Element | null {
  const mates = useOnSheet(props.league);
  if (mates === null) return null;
  return (
    <label class="cs-mine-switch cs-noprint">
      <input
        type="checkbox"
        checked={mates.on}
        onChange={(e) => mates.turn(e.currentTarget.checked)}
      />
      Print my notes on leaguemates
    </label>
  );
}

export function MatesPage(props: { readonly league: string | null }): JSX.Element | null {
  const mates = useOnSheet(props.league);
  if (mates?.on !== true) return null;
  const teams = [...mates.notes].sort((a, b) => a.name.localeCompare(b.name));
  return (
    <section class="cs-mates">
      <h3>Your notes on leaguemates</h3>
      <dl>
        {teams.map((team) => (
          <div key={team.managerId}>
            <dt>{team.name}</dt>
            <dd>{saidWords(team)}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
