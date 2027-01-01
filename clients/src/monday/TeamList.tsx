/** A team by round. A changed pick has last week's player crossed out under it. */
import type { JSX } from "preact";

import type { ChangedPick, MondayDraftOut, MondayPick } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { PlayerPic } from "../ui/PlayerPic";
import { atPick, becauseWords, teamsIn, type TeamRow } from "./model";

/** A drafted player as his picture and his view ask for him: the ids are Sleeper's. */
export const tapped = (p: Pick<MondayPick, "playerId" | "name" | "position" | "nflTeam">) => ({
  playerId: p.playerId,
  name: p.name,
  position: p.position,
  team: p.nflTeam,
  injury: null,
  bySleeperId: true,
});

export function Face(props: { readonly player: Parameters<typeof tapped>[0] }): JSX.Element {
  const player = tapped(props.player);
  return <Tap player={player} pic={<PlayerPic source="sleeper" player={player} />} />;
}

/** One move can change several picks: it is named under the first of them only. */
function firstOf(rows: readonly TeamRow[], changed: ChangedPick): boolean {
  const words = becauseWords(changed);
  const first = rows.find((row) => row.changed !== null && becauseWords(row.changed) === words);
  return words !== "" && first?.changed === changed;
}

export function TeamList(props: {
  readonly draft: MondayDraftOut;
  readonly rows: readonly TeamRow[];
}): JSX.Element {
  const teams = teamsIn(props.draft);
  return (
    <ol class="omo-team">
      {props.rows.map(({ pick, changed }) => (
        <li key={pick.pickNo} class="ot-taps" data-changed={changed === null ? undefined : ""}>
          <span class="omo-at" title={`Pick ${pick.pickNo} overall`}>
            {atPick(pick, teams)}
          </span>
          <Face player={pick} />
          <span class="omo-who">
            <strong>{pick.name}</strong>
            <small>
              {[pick.position, pick.nflTeam, pick.kept ? "Kept" : ""].filter(Boolean).join(" · ")}
            </small>
            {changed !== null && (
              <small class="omo-was">
                <span class="ot-sr">Was </span>
                <s>{changed.was.name}</s>
              </small>
            )}
            {changed !== null && firstOf(props.rows, changed) && (
              <small>{becauseWords(changed)}</small>
            )}
          </span>
        </li>
      ))}
    </ol>
  );
}
