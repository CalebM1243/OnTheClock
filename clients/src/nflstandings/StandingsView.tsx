/** The standings once read: by division, or each conference in order of wins. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { ClubStandingOut, NflStandingsOut } from "../core/api.gen";
import { Table } from "./Table";

const CONFERENCES = ["AFC", "NFC"] as const;
const DIVISIONS = ["East", "North", "South", "West"] as const;
const VIEWS = [
  ["division", "Divisions"],
  ["conference", "Conferences"],
] as const;

function byConferencePlace(a: ClubStandingOut, b: ClubStandingOut): number {
  return a.conferencePlace - b.conferencePlace || a.team.localeCompare(b.team);
}

export function StandingsView(props: {
  readonly standings: NflStandingsOut;
  /** The clubs your players are on; empty with no league chosen. */
  readonly mine: ReadonlySet<string>;
}): JSX.Element {
  const { season, final, behind, clubs } = props.standings;
  const [view, setView] = useState<"division" | "conference">("division");
  const [all, setAll] = useState(false);
  return (
    <>
      <h2 class="onf-year">
        {season} NFL standings{final ? ", final" : ""}
      </h2>
      {behind && <p role="status">A game that has started may not be counted yet.</p>}
      <div class="ot-seg onf-views" role="group" aria-label="Group the clubs">
        {VIEWS.map(([value, words]) => (
          <button
            key={value}
            type="button"
            aria-pressed={value === view}
            onClick={() => setView(value)}
          >
            {words}
          </button>
        ))}
      </div>
      <button type="button" class="ot-btn onf-all" onClick={() => setAll(!all)}>
        {all ? "Fewer columns" : "All columns"}
      </button>
      {props.mine.size > 0 && (
        <p class="onf-note">
          <span class="onf-mine" aria-hidden="true" /> Clubs with your players
        </p>
      )}
      <div class="onf-grid" data-all={all ? "" : undefined}>
        {view === "division"
          ? CONFERENCES.flatMap((conference) =>
              DIVISIONS.map((division) => (
                <Table
                  key={conference + division}
                  title={`${conference} ${division}`}
                  clubs={clubs.filter(
                    (c) => c.conference === conference && c.division === division,
                  )}
                  by="division"
                  mine={props.mine}
                />
              )),
            )
          : CONFERENCES.map((conference) => (
              <Table
                key={conference}
                title={conference}
                clubs={clubs.filter((c) => c.conference === conference).sort(byConferencePlace)}
                by="conference"
                mine={props.mine}
              />
            ))}
      </div>
      <p class="onf-note">
        Clubs with the same win percent are ordered by their games against each other (two clubs),
        then by division record. The NFL has further tiebreakers that are not applied here: those
        clubs show as level.
      </p>
    </>
  );
}
