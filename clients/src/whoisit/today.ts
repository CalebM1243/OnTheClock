/** Who is it? (issue #2880): the day's number and what this browser holds of each game.
 * Small on its own, as Everything reads it too. Results stay here: they are a game, not
 * account data, so signing out leaves them. */

export const KEY = "ontheclock.whoisit.v1";
export const ADDRESS = "/app/who-is-it/";
export const TRIES = 6;

export interface Game {
  readonly guesses: readonly string[];
  readonly won: boolean;
}

export type Games = Readonly<Record<string, Game>>;

export interface GameStore {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

const CENTRAL = new Intl.DateTimeFormat("en-CA", {
  timeZone: "America/Chicago",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

/** 1 on 1 January 2026, by the date in US Central time: the server's own count. */
export function dayNumber(now: Date): number {
  const [year = 0, month = 1, day = 1] = CENTRAL.format(now).split("-").map(Number);
  return (Date.UTC(year, month - 1, day) - Date.UTC(2026, 0, 1)) / 86_400_000 + 1;
}

export const over = (game: Game | undefined): boolean =>
  game !== undefined && (game.won || game.guesses.length >= TRIES);

function isGame(value: unknown): value is Game {
  const game = value as Partial<Game> | null;
  return Array.isArray(game?.guesses) && typeof game.won === "boolean";
}

/** The games kept; none where the browser keeps nothing or holds something else. */
export function loadGames(store: GameStore | null): Games {
  try {
    const held: unknown = JSON.parse(store?.getItem(KEY) ?? "{}");
    const games = Object.entries((held ?? {}) as Record<string, unknown>);
    return Object.fromEntries(games.filter((entry): entry is [string, Game] => isGame(entry[1])));
  } catch {
    return {};
  }
}

export function saveGames(store: GameStore | null, games: Games): void {
  try {
    store?.setItem(KEY, JSON.stringify(games));
  } catch {
    // The browser won't keep it: the game still plays.
  }
}

/** "not played yet", "3 of 6" or "not solved", for today's game. */
export function todayLine(store: GameStore | null, now: Date): string {
  const game = loadGames(store)[String(dayNumber(now))];
  if (game === undefined || !over(game)) return "Today's: not played yet";
  return game.won ? `Today's: ${game.guesses.length} of ${TRIES}` : "Today's: not solved";
}
