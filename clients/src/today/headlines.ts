/** Headlines about players (`GET /api/v1/headlines`, #3107): asking for them, and which of
 * them stand together. A title is a stranger's text, so it is only ever drawn as plain text,
 * and never leaves these pages. No browser globals here. */
import type { HeadlineOut, HeadlinePlayerOut, HeadlinesOut } from "../core/api.gen";
import { clockText, sinceText } from "../core/clock";
import { LOAD_TIMEOUT_MS, request, type LeagueFetch } from "../league/load";

/** The most players one question may name (`MOST_PLAYERS` on the other side). */
const MOST_ASKED = 60;
/** Questions about your own players at most, so many leagues don't ask all day. */
const MOST_QUESTIONS = 5;
const HOUR = 3_600_000;
const SILENT_MS = 6 * HOUR;

export interface Ask {
  readonly players?: readonly string[];
  /** Whose numbers `players` are; Sleeper's without it. */
  readonly platform?: "sleeper" | "espn";
  readonly days?: number;
  /** An earlier answer's `next`. */
  readonly before?: string;
}

export function headlinesPath(ask: Ask): string {
  const query = [
    ask.players && `players=${ask.players.map(encodeURIComponent).join(",")}`,
    ask.platform === "espn" && "platform=espn",
    ask.days !== undefined && `days=${ask.days}`,
    // Its "+" would be read as a space.
    ask.before !== undefined && `before=${encodeURIComponent(ask.before)}`,
  ].filter(Boolean);
  return `/api/v1/headlines${query.length > 0 ? `?${query.join("&")}` : ""}`;
}

/** Only an https address is ever a link, whatever came. */
const usable = (h: HeadlineOut): boolean =>
  typeof h.title === "string" &&
  typeof h.url === "string" &&
  h.url.startsWith("https://") &&
  Array.isArray(h.players) &&
  h.players.length > 0;

function read(body: unknown): HeadlinesOut | null {
  const got = body as Partial<HeadlinesOut> | null;
  if (typeof got !== "object" || !Array.isArray(got?.headlines)) return null;
  return {
    lastRead: got.lastRead ?? null,
    next: got.next ?? null,
    headlines: (got.headlines as readonly HeadlineOut[]).filter(usable),
  };
}

/** Never throws. `"off"`: headlines are switched off; `null`: they couldn't be read. */
export async function loadHeadlines(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  ask: Ask,
): Promise<HeadlinesOut | "off" | null> {
  const got = await request<{ readonly found: HeadlinesOut | "off" | null }>(
    fetchFn,
    baseUrl,
    token,
    headlinesPath(ask),
    async (answer) => {
      if (answer.status === 404) return { found: "off" };
      return { found: answer.status === 200 ? read(await answer.json()) : null };
    },
    LOAD_TIMEOUT_MS,
  );
  return "kind" in got ? null : got.found;
}

/** Each story once, the newest first. */
export function merged(...lists: readonly (readonly HeadlineOut[])[]): readonly HeadlineOut[] {
  const byUrl = new Map(lists.flat().map((h) => [h.url, h]));
  return [...byUrl.values()].sort((a, b) => b.time.localeCompare(a.time));
}

export interface Asked {
  readonly platform: "sleeper" | "espn";
  readonly ids: readonly string[];
}

/** The same players named once, in as many questions as they need. */
export function questions(asked: readonly Asked[], days: number): readonly Ask[] {
  return (["sleeper", "espn"] as const)
    .flatMap((platform) => {
      const ids = [...new Set(asked.filter((a) => a.platform === platform).flatMap((a) => a.ids))];
      const parts = Array.from({ length: Math.ceil(ids.length / MOST_ASKED) }, (_, i) =>
        ids.slice(i * MOST_ASKED, (i + 1) * MOST_ASKED),
      );
      return parts.map((players): Ask => ({ players, platform, days }));
    })
    .slice(0, MOST_QUESTIONS);
}

/** What was written about one man on one day, the newest first. */
export interface Group<T> {
  readonly day: string;
  readonly player: HeadlinePlayerOut;
  readonly at: T;
  readonly headlines: readonly HeadlineOut[];
}

/** One group for each man and day; `newest first` in, and out. A story about several stands
 * with the one `rank` puts first. The day is the page's own, which is counted in UTC. */
export function grouped<T extends { readonly rank: number }>(
  headlines: readonly HeadlineOut[],
  standing: (player: HeadlinePlayerOut) => T,
): readonly Group<T>[] {
  const groups = new Map<string, Group<T> & { headlines: HeadlineOut[] }>();
  for (const headline of headlines) {
    const [first] = headline.players
      .map((player) => ({ player, at: standing(player) }))
      .sort((a, b) => a.at.rank - b.at.rank);
    if (first === undefined) continue;
    const day = headline.time.slice(0, 10);
    const key = `${day}|${first.player.playerId}`;
    const group = groups.get(key);
    if (group === undefined) groups.set(key, { day, ...first, headlines: [headline] });
    else group.headlines.push(headline);
  }
  return [...groups.values()];
}

/** "No new headlines since 2:10 PM", once the source has said nothing for hours. */
export function silentWords(lastRead: string | null, now: number): string | null {
  const at = lastRead === null ? Number.NaN : Date.parse(lastRead);
  if (!(now - at >= SILENT_MS)) return null;
  // A weekday says which day only within the week.
  if (now - at < 6 * 24 * HOUR) return `No new headlines since ${sinceText(at, now)}.`;
  const day = new Date(at).toLocaleDateString("en-US", { month: "long", day: "numeric" });
  return `No new headlines since ${day}, ${clockText(at)}.`;
}
