/**
 * "Your roster" for a dynasty league: what the team is worth, where that stands in the
 * league, and its players, by the values the Dynasty page shows (issue #1405). It says what
 * is there and leaves the deciding to the reader.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { DynastyRosterOut, DynastyRosterPlayer } from "../core/api.gen";
import {
  failure,
  type Failure,
  LOAD_TIMEOUT_MS,
  loadChoice,
  request,
  SLEEPER_404,
  UNEXPECTED,
} from "./load";
import { PicturesFrom } from "./pics";
import { Half, PlayerRow } from "./PlayerRow";
import { Figure } from "./TeamRow";
import type { TabProps } from "./types";

/** Players shown at first: ten where they stand in two columns, five on a phone (the style
 * sheet hides the rest there). */
export const TOP = 10;
const TOP_PHONE = 5;

function looksLikeRoster(body: unknown): body is DynastyRosterOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    Array.isArray(value.players) &&
    value.players.length > 0 &&
    typeof value.total === "number" &&
    typeof value.rank === "number" &&
    typeof value.teams === "number"
  );
}

/** A roster read: its values, "none" for a league or team that has none to show (not a
 * Sleeper dynasty league, or no players yet), or why it failed. */
export type RosterRead =
  { readonly kind: "ok"; readonly roster: DynastyRosterOut } | { readonly kind: "none" } | Failure;

/** The person's roster with its values, `undefined` while it is read, and a way to read it
 * again. */
export function useDynastyRoster(props: TabProps & { readonly leagueId: string | null }): {
  readonly read: RosterRead | undefined;
  readonly again: () => void;
} {
  const { fetch, serverUrl, token, storage, platform, leagueId } = props;
  const username = loadChoice(storage)?.username ?? "";
  const asks = platform === "sleeper" && leagueId !== null && username !== "";
  const [read, setRead] = useState<RosterRead | undefined>(asks ? undefined : { kind: "none" });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!asks) {
      setRead({ kind: "none" });
      return undefined;
    }
    let live = true;
    setRead(undefined);
    const path =
      `/api/v1/sleeper/leagues/${encodeURIComponent(leagueId)}/dynasty-roster` +
      `?user=${encodeURIComponent(username)}`;
    void request<RosterRead>(
      fetch,
      serverUrl,
      token,
      path,
      async (answer, sent) => {
        if (answer.status === 409) return { kind: "none" };
        if (answer.status !== 200) return failure(answer.status, sent, SLEEPER_404);
        const body = await answer.json();
        return looksLikeRoster(body)
          ? { kind: "ok", roster: body }
          : { kind: "problem", message: UNEXPECTED };
      },
      LOAD_TIMEOUT_MS,
    ).then((got) => {
      if (live) setRead(got);
    });
    return () => {
      live = false;
    };
  }, [asks, leagueId, username, fetch, serverUrl, token, attempt]);
  return { read, again: () => setAttempt((n) => n + 1) };
}

/** "1st", "2nd", "3rd", "11th". */
export function place(rank: number): string {
  const tens = rank % 100;
  const end = tens > 10 && tens < 14 ? "th" : (["th", "st", "nd", "rd"][rank % 10] ?? "th");
  return `${rank}${end}`;
}

function Player({ player }: { readonly player: DynastyRosterPlayer }): JSX.Element {
  const name = player.name ?? "Unknown player";
  const about = { ...player, name, team: player.team ?? "FA" };
  return (
    <li class="otl-advice otl-row">
      <PlayerRow
        first={
          <Half
            player={about}
            text={name}
            note={player.age === null ? null : `Age ${player.age}`}
          />
        }
        points={player.value === null ? null : player.value.toFixed(0)}
        tags={player.value === null ? [{ short: "No value", full: NO_VALUE }] : []}
      />
    </li>
  );
}

const NO_VALUE = "He is not on the dynasty list the values come from";

export function DynastyRoster(props: { readonly roster: DynastyRosterOut }): JSX.Element {
  const { roster } = props;
  const [all, setAll] = useState(false);
  const { players } = roster;
  return (
    <section class="ots-card otl-worth" aria-labelledby="otl-worth-title">
      <h2 id="otl-worth-title" data-page-heading>
        Your roster
      </h2>
      <p class="otl-worth-sum">
        <Figure under="total value">{roster.total.toLocaleString("en-US")}</Figure>{" "}
        <Figure under={`of ${roster.teams} teams`}>{place(roster.rank)}</Figure>
      </p>
      <p class="otl-note">
        {roster.format === "sf" ? "Superflex" : "1 QB"} values from the Dynasty page. Draft picks
        aren't counted.
      </p>
      <PicturesFrom platform="sleeper">
        <p class="otl-worth-head">
          <span>Value</span>
          <span aria-hidden="true">Value</span>
        </p>
        <ul class="otl-worth-list" data-all={all}>
          {(all ? players : players.slice(0, TOP)).map((player) => (
            <Player key={player.playerId} player={player} />
          ))}
        </ul>
      </PicturesFrom>
      <div class="otl-worth-go">
        {players.length > TOP_PHONE && (
          <button
            type="button"
            class="ot-btn"
            aria-expanded={all}
            data-few={players.length <= TOP}
            onClick={() => setAll((open) => !open)}
          >
            {all ? "Show fewer" : `Show all ${players.length} players`}
          </button>
        )}
        <a class="ot-btn" href="/app/dynasty/#trade">
          Check a trade
        </a>
      </div>
    </section>
  );
}
