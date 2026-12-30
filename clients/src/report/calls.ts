/**
 * "Did we call it?" (issue #3048): how many of the other teams' picks we had among our first
 * three guesses, once a followed draft is over, beside what average pick order would have
 * named. The server counts them (`called.py`); here is the asking and the words.
 */
import type { CalledAnswer, CalledCard, CalledCount, DraftSnapshot } from "../core/api.gen";
import { ask, unanswered } from "../core/ask";
import type { TagsFetch } from "../core/tags";
import { teamChoices } from "../core/view";

const TIMEOUT_MS = 10_000;
/** Fewer counted picks than this and no percent is given. */
const PERCENT_FROM = 50;
/** A team with fewer picks than this is not called hard to read. */
const TEAM_FROM = 5;

/** Where the draft's card is, or null for a draft that has none. An ESPN or Yahoo draft goes
 * by its league: its own id is made anew each time the draft room is opened. */
export function calledPath(snapshot: DraftSnapshot): string | null {
  const { platform, draftId, leagueId, season, settings } = snapshot.context;
  if (settings.draftType === "auction" || !/^\d{4}$/.test(season)) return null;
  const draft = platform === "sleeper" ? draftId : (leagueId ?? draftId);
  return `/api/v1/called/${platform}/${encodeURIComponent(draft)}?season=${season}`;
}

const NONE: CalledAnswer = { status: "none", card: null };

/** What the server said, and "none" for anything it wouldn't say. */
function readCalled(value: unknown): CalledAnswer {
  const { status, card } = (value ?? {}) as Partial<CalledAnswer>;
  if (status === "working") return { status, card: null };
  const whole =
    typeof card?.picks === "number" &&
    [card.rounds, card.teams, card.best, card.missed].every(Array.isArray);
  return status === "ready" && whole && card.picks > 0 ? { status, card } : NONE;
}

/** Never throws; null when there is no answer to go by. */
export async function loadCalled(
  fetchFn: TagsFetch,
  baseUrl: string,
  token: string,
  path: string,
): Promise<CalledAnswer | null> {
  const got = await ask(fetchFn, baseUrl, token, path, {}, TIMEOUT_MS, async (answer) =>
    answer.status === 200 ? readCalled(await answer.json()) : null,
  );
  return unanswered(got) ? null : got;
}

const picks = (count: number): string => (count === 1 ? "1 pick" : `${count} picks`);
const percent = (part: number, whole: number): string => `${Math.round((100 * part) / whole)}%`;

export function chanceWords(chance: number): string {
  if (chance < 0.01) return "under 1%";
  return chance > 0.99 ? "over 99%" : `${Math.round(chance * 100)}%`;
}

/** The one big line. Whoever named more comes first, in the same words and the same place. */
export function headline(card: CalledCard): string {
  const { three: ours, averageThree: average } = card;
  const all = picks(card.picks);
  if (average > ours) {
    return `Average pick order named ${average} of ${all} in its first three guesses. We named ${ours}.`;
  }
  const other =
    average === ours
      ? "Average pick order would have named just as many."
      : `Average pick order would have named ${average}.`;
  return `We named ${ours} of ${all} in our first three guesses. ${other}`;
}

/** The very first guesses, with percents once there are picks enough for them. */
export function firstGuess(card: CalledCard): string {
  const { first, averageFirst: average } = card;
  const share = (part: number): string =>
    card.picks < PERCENT_FROM ? `${part}` : `${part} (${percent(part, card.picks)})`;
  return `Right with the very first guess: we were ${share(first)}, average pick order ${share(average)}.`;
}

/** The team we named the smallest share of; null when all were alike or had few picks. */
export function hardest(card: CalledCard, snapshot: DraftSnapshot): string | null {
  const enough = card.teams.filter((team) => team.picks >= TEAM_FROM);
  const share = (team: CalledCount): number => team.ours / team.picks;
  const [low, next] = [...enough].sort((a, b) => share(a) - share(b));
  if (low === undefined || next === undefined || share(low) === share(next)) return null;
  const name = teamName(snapshot, low.of);
  return `Hardest to read: ${name}. We named ${low.ours} of their ${picks(low.picks)}.`;
}

export function teamName(snapshot: DraftSnapshot, slot: number): string {
  return teamChoices(snapshot).find((team) => team.slot === slot)?.name ?? `Team ${slot}`;
}

export function roundWords(round: CalledCount): string {
  return `Round ${round.of}: we named ${round.ours} of ${picks(round.picks)}, average pick order ${round.average}`;
}

export function sinceWords(card: CalledCard): string | null {
  return card.since === 1
    ? null
    : `We joined this draft at pick ${card.since}, so the picks before it aren't counted.`;
}
