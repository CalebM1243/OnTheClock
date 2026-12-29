/** Talking to `/api/v1/practice/monday` (docs/PRACTICE.md). No browser globals here. */
import type { MondayIn, MondayOut, NewsOut } from "../core/api.gen";
import { loadNews } from "../today/load";
import { call, espnLeagues, leagueRead, type Answer, type Client } from "../practice/load";
import type { Team } from "../practice/load";
import type { Source } from "../site/league-setup";

/** A league this page can be about. */
export interface League {
  readonly platform: "sleeper" | "espn";
  readonly id: string;
}

export function leagueOf(source: Source): League | null {
  return source.kind === "sleeper" || source.kind === "espn"
    ? { platform: source.kind, id: source.id }
    : null;
}

export interface Asked {
  readonly week?: string | undefined;
  readonly player?: string | undefined;
}

const where = (league: League, asked: Asked = {}): string =>
  new URLSearchParams({
    platform: league.platform,
    league: league.id,
    ...(asked.week === undefined ? {} : { week: asked.week }),
    ...(asked.player === undefined ? {} : { player: asked.player }),
  }).toString();

/** The newest Monday mock (or a week's). An ESPN league is asked for first, which brings
 * the account's saved read of it to hand. */
export const readMonday = (
  client: Client,
  league: League,
  asked?: Asked,
): Promise<Answer<MondayOut>> => call<MondayOut>(client, `/monday?${where(league, asked)}`);

export async function switchOn(client: Client, body: MondayIn): Promise<Answer<MondayOut>> {
  if (body.platform === "espn") await espnLeagues(client);
  return call<MondayOut>(client, "/monday", "PUT", body);
}

export const switchOff = (client: Client, league: League): Promise<Answer<null>> =>
  call<null>(client, `/monday?${where(league)}`, "DELETE");

/** A Sleeper league's teams, to say which is yours. */
export async function teamsOf(client: Client, league: League): Promise<Answer<readonly Team[]>> {
  const read = await leagueRead(client, league.id);
  return read.ok ? { ok: true, value: read.value.teams } : read;
}

/** The week's news by player; an empty list when it can't be read, as it is only an extra. */
export async function newsOf(client: Client): Promise<ReadonlyMap<string, NewsOut>> {
  const got = await loadNews(client.fetch, client.baseUrl, client.token);
  const rows = got.kind === "ok" ? got.news.rows : [];
  // Newest first, as the server sends them: a later day never hides a newer one.
  const out = new Map<string, NewsOut>();
  for (const row of [...rows].sort((a, b) => b.day.localeCompare(a.day))) {
    if (!out.has(row.playerId)) out.set(row.playerId, row);
  }
  return out;
}
