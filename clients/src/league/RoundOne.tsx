/**
 * Who picks where in round 1, with names (#3152), from the league's scouting report: its
 * own script, asked for only once the order is set. Nothing is shown until names are in.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { ScoutingReport } from "../core/api.gen";
import { ordinal } from "../core/format";
import { loadScouting } from "../scouting/load";
import type { LeagueFetch } from "./load";

export interface RoundOneProps {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly platform: "sleeper" | "espn";
  readonly leagueId: string;
  readonly teams: number;
  readonly slot: number;
}

/** A name for each spot; none where the report doesn't say. */
export function spots(
  report: Pick<ScoutingReport, "leaguemates">,
  teams: number,
  slot: number,
): readonly (string | null)[] {
  const names = new Map(report.leaguemates.map((m) => [m.teamSlot, m.teamName]));
  return Array.from({ length: teams }, (_, i) =>
    i + 1 === slot ? "You" : (names.get(i + 1) ?? null),
  );
}

export function RoundOne(props: RoundOneProps): JSX.Element | null {
  const { fetch, serverUrl, token, platform, leagueId, teams, slot } = props;
  const [list, setList] = useState<readonly (string | null)[] | null>(null);
  useEffect(() => {
    let live = true;
    void loadScouting(fetch, serverUrl, token, leagueId, undefined, platform).then((got) => {
      if (!live || got.kind !== "ok") return;
      const found = spots(got.report, teams, slot);
      // Only the person's own spot would say nothing the row above doesn't.
      if (found.some((name, i) => name !== null && i + 1 !== slot)) setList(found);
    });
    return () => void (live = false);
  }, [fetch, serverUrl, token, platform, leagueId, teams, slot]);
  if (list === null) return null;
  return (
    <section class="ots-card otl-roundone" aria-labelledby="otl-roundone-title">
      <h2 id="otl-roundone-title">Who picks where in round 1</h2>
      <ol>
        {list.map((name, i) => (
          <li key={i} data-you={name === "You" ? "" : undefined}>
            <span>{ordinal(i + 1)}</span> {name ?? "Name not known"}
          </li>
        ))}
      </ol>
    </section>
  );
}
