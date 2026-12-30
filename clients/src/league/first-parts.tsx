/** What the two ways to look at the first rounds share: a player's tap, the wait, the notes
 * and the press that fills My plan. */
import type { JSX } from "preact";

import type { BoardFetch } from "../board/load";
import { FillButton } from "../board/plan/FillButton";
import type { Found } from "../board/plan/fill";
import { MAX_ROUNDS } from "../board/plan/model";
import type { Client } from "../practice/load";
import type { Asked } from "./first-rounds";

/** A man Sleeper's list holds, as the player view asks for him. */
export const tapped = (player: {
  readonly playerId: string;
  readonly name: string;
  readonly position: string | null;
  readonly nflTeam: string | null;
}) => ({
  playerId: player.playerId,
  name: player.name,
  position: player.position,
  team: player.nflTeam,
  injury: null,
  bySleeperId: true,
});

export const when = (played: string): string =>
  new Date(played).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });

/** "Use as my plan": the three of each round, into the league's plan. */
export function UsePlan(props: {
  readonly plan: PlanFor;
  readonly found: () => readonly Found[];
}): JSX.Element {
  const { client, asked } = props.plan;
  const server = {
    fetch: client.fetch as BoardFetch,
    serverUrl: client.baseUrl,
    token: client.token,
  };
  const league = `${asked.platform}:${asked.leagueId}`;
  return (
    <FillButton
      server={server}
      label="Use as my plan"
      fill={() => ({ league, found: props.found(), count: MAX_ROUNDS, spot: asked.spot })}
    />
  );
}

export interface PlanFor {
  readonly client: Client;
  readonly asked: Asked;
}

/** The bar while drafts are played, and the way out. */
export function Waiting(props: {
  readonly what: string;
  readonly done: number;
  readonly total: number;
  readonly note: string;
  readonly onStop: () => void;
}): JSX.Element {
  const { done, total } = props;
  return (
    <>
      <p role="status">
        {props.what}
        {total > 0 ? `: ${done} of ${total} drafts` : "…"}
      </p>
      {total > 0 && <progress value={done} max={total} aria-label="Drafts played" />}
      <p class="otl-note">{props.note}</p>
      <button type="button" class="ot-btn" onClick={props.onStop}>
        Stop
      </button>
    </>
  );
}

export function LeftOut({ notes }: { readonly notes: readonly string[] }): JSX.Element {
  return (
    <>
      {notes.map((note) => (
        <p key={note} class="otl-note">
          {note}
        </p>
      ))}
    </>
  );
}
