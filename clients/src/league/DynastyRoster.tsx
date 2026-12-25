/**
 * "Your roster" for a dynasty league: what the team is worth, where that stands in the
 * league, and its players, by the values the Dynasty page shows (issue #1405). It says what
 * is there and leaves the deciding to the reader.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { DynastyRosterOut, DynastyRosterPlayer } from "../core/api.gen";
import { LOAD_TIMEOUT_MS, loadChoice, request } from "./load";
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

/** The person's roster with its values: undefined while it is read, null for none (not a
 * Sleeper dynasty league, no team in it, or a read that failed). One request at most. */
export function useDynastyRoster(
  props: TabProps & { readonly leagueId: string | null },
): DynastyRosterOut | null | undefined {
  const { fetch, serverUrl, token, storage, platform, leagueId } = props;
  const username = loadChoice(storage)?.username ?? "";
  const asks = platform === "sleeper" && leagueId !== null && username !== "";
  const [got, setGot] = useState<DynastyRosterOut | null | undefined>(asks ? undefined : null);
  useEffect(() => {
    if (!asks) {
      setGot(null);
      return undefined;
    }
    let live = true;
    setGot(undefined);
    const path =
      `/api/v1/sleeper/leagues/${encodeURIComponent(leagueId)}/dynasty-roster` +
      `?user=${encodeURIComponent(username)}`;
    void request<{ kind: "ok"; body: unknown }>(
      fetch,
      serverUrl,
      token,
      path,
      async (answer) => ({
        kind: "ok",
        body: answer.status === 200 ? await answer.json() : null,
      }),
      LOAD_TIMEOUT_MS,
    ).then((answer) => {
      if (live) setGot("body" in answer && looksLikeRoster(answer.body) ? answer.body : null);
    });
    return () => {
      live = false;
    };
  }, [asks, leagueId, username, fetch, serverUrl, token]);
  return got;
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
