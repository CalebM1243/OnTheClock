/** The book's reads: the loaders the League pages use, one after another (a Sleeper
 * league's first read is many calls), each shown as it comes. */
import type {
  AwardsOut,
  BuiltOut,
  PlayoffOdds,
  PrizesOut,
  SeasonDraftReport,
  TransactionCard,
} from "../core/api.gen";
import { loadAwards } from "../league/awards-load";
import { loadBuilt } from "../league/built-load";
import { loadDraftReport } from "../league/draft-load";
import { loadTransactions, type Failure, type LeagueFetch, type Platform } from "../league/load";
import { loadPlayoffOdds } from "../league/oddsLoad";
import { loadPrizes } from "../league/prizes-load";
import { loadEnded, type Ended } from "../season/end";

export interface BookRead {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string;
}

/** A part's data: `undefined` while it is read, `null` when it is left out. */
export interface Book {
  readonly card: TransactionCard;
  readonly ended?: Ended | null | undefined;
  readonly odds?: PlayoffOdds | null | undefined;
  readonly draft?: SeasonDraftReport | null | undefined;
  readonly awards?: AwardsOut | null | undefined;
  readonly prizes?: PrizesOut | null | undefined;
  readonly built?: BuiltOut | null | undefined;
}

type Step = (read: BookRead, book: Book, user: string | undefined) => Promise<Partial<Book>>;

const STEPS: readonly Step[] = [
  async (read, book) => {
    const ended = await loadEnded({ ...read, card: book.card });
    return { ended: ended.kind === "over" ? ended : null };
  },
  async ({ fetch, serverUrl, token, platform, leagueId, username }) => {
    const got = await loadPlayoffOdds(fetch, serverUrl, token, { platform, leagueId, username });
    return { odds: got.kind === "ok" ? got.odds : null };
  },
  async ({ fetch, serverUrl, token, platform, leagueId }, _book, user) => {
    const got = await loadDraftReport(fetch, serverUrl, token, platform, leagueId, undefined, user);
    return { draft: got.kind === "ok" ? got.report : null };
  },
  async ({ fetch, serverUrl, token, platform, leagueId }, _book, user) => {
    const got = await loadAwards(fetch, serverUrl, token, platform, leagueId, user);
    return { awards: got.kind === "ok" ? got.awards : null };
  },
  async ({ fetch, serverUrl, token, platform, leagueId }) => {
    const got = await loadPrizes(fetch, serverUrl, token, platform, leagueId);
    return { prizes: got.kind === "ok" ? got.prizes : null };
  },
  async ({ fetch, serverUrl, token, platform, leagueId }, _book, user) => {
    const got = await loadBuilt(fetch, serverUrl, token, platform, leagueId, user);
    return { built: got.kind === "ok" ? got.built : null };
  },
];

/** Reads the graded card, then every other part in turn, telling `show` after each.
 * Returns why the card couldn't be read, or `null`. Stops once `live` says so. */
export async function readBook(
  read: BookRead,
  show: (book: Book, done: boolean) => void,
  live: () => boolean,
): Promise<Failure | null> {
  const { serverUrl, fetch, token, platform, leagueId } = read;
  const user = read.username === "" ? undefined : read.username;
  const card = await loadTransactions(fetch, serverUrl, token, platform, leagueId, user);
  if (card.kind !== "ok") return card;
  let book: Book = { card: card.card };
  for (const step of STEPS) {
    if (!live()) return null;
    show(book, false);
    book = { ...book, ...(await step(read, book, user)) };
  }
  if (live()) show(book, true);
  return null;
}
