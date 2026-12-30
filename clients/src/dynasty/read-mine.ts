/** The roster read of "Your dynasty roster", for the ids alone. A league that isn't a
 * Sleeper dynasty one answers with an error, and nothing is marked. */
import { ask, unanswered } from "../core/ask";
import type { TextStore } from "../dashboard/remembered";
import { loadChoice } from "../league/load";
import { loadSetup } from "../site/league-setup";
import type { DynastyFetch } from "./load";

export async function readMine(
  storage: TextStore,
  fetch: DynastyFetch,
  serverUrl: string,
  token: string,
): Promise<ReadonlySet<string>> {
  const { source } = loadSetup(storage);
  const choice = loadChoice(storage);
  if (source.kind !== "sleeper" || choice?.leagueId !== source.id) return new Set();
  const path =
    `/api/v1/sleeper/leagues/${encodeURIComponent(choice.leagueId)}/dynasty-roster` +
    `?user=${encodeURIComponent(choice.username)}`;
  const got = await ask(
    fetch,
    serverUrl,
    token,
    path,
    { method: "GET" },
    20_000,
    async (answer): Promise<ReadonlySet<string>> => {
      if (answer.status !== 200) return new Set();
      const body = (await answer.json()) as { players?: readonly { playerId: string }[] } | null;
      return new Set((body?.players ?? []).map((p) => p.playerId));
    },
  );
  return unanswered(got) ? new Set() : got;
}
