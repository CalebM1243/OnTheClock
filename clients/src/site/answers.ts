/**
 * The answer to a question typed in search (issue #3109): asked of the same address as the
 * page that shows it, and said in that page's words. Nothing is worked out here. Loaded
 * with Answer.tsx, once a question is recognized.
 */
import type { PlayerAnswer, SwapAnswer, TradeAnalysisOut, TradeSideOut } from "../core/api.gen";
import { unratedWords } from "../core/idp";
import { timeOf, type TimeOfYear } from "../league/kickoff";
import { findPlayer } from "../league/find-player";
import { dayAndTime, howToAdd } from "../league/move-row";
import { confidenceLine, verdictWords } from "../league/trade-words";
import { writeKept } from "../league/trade-kept";
import { analyzeTrade, loadTradeLeague, signed } from "../league/trade-load";
import { helpWords } from "../player/help-words";
import { askStart, toAddress, type Choice, type StartPlayer } from "../start/load";
import { expected, gameLine, verdict as startVerdict, WHY } from "../start/words";
import { leaveTrade } from "../tradecheck/carry";
import { checkTrade, requestBody, verdict as tradeVerdict } from "../tradecheck/load";
import {
  bestFree,
  failed,
  hisNews,
  inLeague,
  lastLeague,
  LEAGUE,
  leaguePage,
  NO_LEAGUE,
  notHere,
  plainRow,
  SIGN_IN,
  tokenOf,
  whenPlays,
  type AskPlace,
  type League,
  type Told,
  type ToldRow,
} from "./answer-parts";
import type { About, FreeSpot } from "./ask";
import type { FoundName } from "./find-names";
import { TRADE_CHART } from "./links-to";
import { ownSetup, scoredFor } from "./own-setup";
import { loadOwners } from "./owners";

/** A question with every name settled on one man. */
export type Settled =
  | { readonly kind: "start"; readonly who: readonly FoundName[] }
  | {
      readonly kind: "trade";
      readonly give: readonly FoundName[];
      readonly get: readonly FoundName[];
    }
  | { readonly kind: "drop"; readonly drop: FoundName; readonly add: FoundName }
  | { readonly kind: "owner"; readonly who: FoundName }
  | { readonly kind: "player"; readonly who: FoundName; readonly about: About }
  | { readonly kind: "free"; readonly position: FreeSpot }
  | { readonly kind: "game" }
  | { readonly kind: "news"; readonly who: FoundName };

// ---- Who to start -------------------------------------------------------------------

function startRow(one: StartPlayer, known: readonly FoundName[]): ToldRow {
  const asked = known.find((player) => player.playerId === one.playerId);
  const { playerId, position, team } = one;
  return {
    player: { playerId, position, team, name: one.name ?? asked?.name ?? "" },
    points: one.why === null ? expected(one).toFixed(1) : "–",
    note: one.why === null ? gameLine(one, dayAndTime) : WHY[one.why],
  };
}

/** With all of them at one position, who else there is; and what is new about the first. */
function afterStart(who: readonly FoundName[]): readonly string[] {
  const [first] = who;
  if (first === undefined) return [];
  const same = who.every((one) => one.position === first.position);
  return [...(same ? bestFree(first.position) : []), ...hisNews(first.name, first.position)];
}

/** The months leagues draft in: who to start is who to draft. */
const BEFORE_WEEK_ONE: ReadonlySet<TimeOfYear> = new Set(["off", "august"]);

async function start(who: readonly FoundName[], place: AskPlace): Promise<Told> {
  const setup = await ownSetup(place);
  const choice: Choice = {
    players: who.map((one) => one.playerId),
    scoring: setup.scoring,
    passTd: setup.passTd === 6 ? "6" : "4",
    te: setup.tePremium >= 1 ? "1" : setup.tePremium > 0 ? "0.5" : "0",
  };
  const go = { label: "Open Who to start", href: `/app/start/${toAddress(choice)}` };
  const got = await askStart(place.fetch, place.serverUrl, tokenOf(place), choice);
  if (got.kind === "needs-key") return SIGN_IN;
  if (got.kind === "problem") return failed(got.message, go, who.map(plainRow));
  const { week, message, players } = got.value;
  if (week === null && BEFORE_WEEK_ONE.has(timeOf(Date.now()))) {
    const { draftFirst } = await import("./answers-more");
    return draftFirst(who, setup, place);
  }
  if (week === null) return failed(message ?? undefined, go, who.map(plainRow));
  const said = startVerdict(players);
  return {
    headline: said.headline,
    ...(said.detail === "" ? {} : { detail: said.detail }),
    rows: players.map((one) => startRow(one, who)),
    next: afterStart(who),
    ...scoredFor(setup),
    go,
  };
}

// ---- A trade ------------------------------------------------------------------------

type TradeLeague = Extract<Awaited<ReturnType<typeof loadTradeLeague>>, { kind: "ok" }>["league"];

/** The one team that has all of them, and their ids in this league. */
function teamWith(league: TradeLeague, players: readonly FoundName[], espn: boolean) {
  for (const team of league.teams) {
    const theirs = players.map((asked) =>
      team.players.find((one) => (espn ? sameMan(one, asked) : one.playerId === asked.playerId)),
    );
    const all = theirs.filter((one) => one !== undefined);
    if (all.length === players.length) return { team, ids: all.map((one) => one.playerId) };
  }
  return null;
}

const letters = (name: string): string =>
  name
    .normalize("NFD")
    .toLowerCase()
    .replace(/[^a-z ]/g, "")
    .replace(/ (?:jr|sr|ii|iii|iv|v)$/, "")
    .replaceAll(" ", "");

/** ESPN numbers its players its own way: they are matched by name and position, a defense by
 * its club. */
const sameMan = (a: Pick<FoundName, "name" | "position" | "team">, b: FoundName): boolean =>
  a.position === b.position &&
  (b.position === "DEF" ? a.team === b.team : letters(a.name) === letters(b.name));

/** The page's own words for this trade, from the person's side where they are in it. */
function judged(
  analysis: TradeAnalysisOut,
  mine: string | undefined,
): Pick<Told, "headline" | "detail"> {
  const unrated = analysis.sides.flatMap((side) => side.gets.filter((p) => p.unrated === true));
  if (unrated.length > 0) return { headline: unratedWords(unrated.map((p) => p.name)) };
  const { confidence, weeksCounted } = analysis;
  const side = (id: string | null | undefined): TradeSideOut | undefined =>
    analysis.sides.find((one) => one.teamId === id);
  const yours = side(mine);
  const aWeek = (one: TradeSideOut): string =>
    `${signed(one.value / Math.max(weeksCounted, 1))} points a week`;
  const odds = confidenceLine(analysis, mine ?? null);
  if (yours !== undefined)
    return { headline: `${verdictWords(yours.value)}: ${aWeek(yours)}.`, detail: odds };
  const ahead = side(confidence.favoured);
  return { headline: ahead === undefined ? odds : `${ahead.label} is ahead.`, detail: odds };
}

/** The trade between two teams of the league; null when it isn't one (then it is judged
 * without a league). */
async function leagueTrade(
  give: readonly FoundName[],
  get: readonly FoundName[],
  league: League,
  place: AskPlace,
): Promise<Told | null> {
  const { fetch, serverUrl, token, platform, leagueId } = league;
  const read = await loadTradeLeague(
    fetch,
    serverUrl,
    token,
    platform,
    leagueId,
    league.username,
    undefined,
    false,
    true,
  );
  const page = { label: "Open Trades", href: leaguePage("trade") };
  if (read.kind === "over") return { ...failed(read.message, page), ...inLeague(league) };
  if (read.kind !== "ok") return null;
  const byName = platform !== "sleeper";
  const from = teamWith(read.league, give, byName);
  const to = teamWith(read.league, get, byName);
  if (from === null || to === null || from.team.teamId === to.team.teamId) return null;
  const trade = {
    teamA: from.team.teamId,
    teamB: to.team.teamId,
    aGives: from.ids,
    bGives: to.ids,
  };
  const go = {
    label: "Open in Trades",
    href: leaguePage("trade"),
    again: true as const,
    before: () =>
      writeKept(place.tab, `${platform}:${leagueId}`, {
        teamA: trade.teamA,
        teamB: trade.teamB,
        givesA: trade.aGives,
        givesB: trade.bGives,
        view: "check",
        checked: true,
      }),
  };
  const got = await analyzeTrade(fetch, serverUrl, token, platform, leagueId, trade);
  const rows = tradeRows(give, get, from.team.label, to.team.label);
  if (got.kind !== "ok") {
    return failed(got.kind === "needs-key" ? undefined : got.message, go, rows);
  }
  const mine = read.league.teams.find((team) => team.mine)?.teamId;
  return { ...judged(got.analysis, mine), rows, ...inLeague(league), go };
}

const tradeRows = (
  give: readonly FoundName[],
  get: readonly FoundName[],
  from: string,
  to: string,
): readonly ToldRow[] => [
  ...give.map((player) => ({ player, note: from })),
  ...get.map((player) => ({ player, note: to })),
];

async function trade(
  give: readonly FoundName[],
  get: readonly FoundName[],
  place: AskPlace,
): Promise<Told> {
  const league = lastLeague(place);
  const told = league === null ? null : await leagueTrade(give, get, league, place);
  if (told !== null) return told;
  const go = {
    label: "Open Trade values",
    href: TRADE_CHART,
    before: () => leaveTrade(place.store, { give: [...give], get: [...get] }),
  };
  const ids = (players: readonly FoundName[]): string[] => players.map((one) => one.playerId);
  const body = requestBody(await ownSetup(place), ids(give), ids(get), []);
  const got = await checkTrade(place.fetch, place.serverUrl, tokenOf(place), body);
  const rows = tradeRows(give, get, "You give", "You get");
  if (got.kind === "needs-key") return SIGN_IN;
  if (got.kind === "problem") return failed(got.message, go, rows);
  const { change, weeksCounted } = got.value;
  return { headline: `${tradeVerdict(change, weeksCounted)}.`, rows, go };
}

// ---- One player for another, and who has him ----------------------------------------

/** A Sleeper league knows him by his number, ESPN by his name: "Texans D/ST" for the
 * Houston Texans. */
const askedAs = (player: FoundName, league: League): string =>
  league.platform === "sleeper"
    ? player.playerId
    : player.position === "DEF"
      ? `${player.name.split(" ").at(-1)} D/ST`
      : player.name;

const hisView = (league: string, name: string): Told["go"] => ({
  label: `Open ${name}`,
  href: leaguePage(`waivers/p/${league}`),
});

/** A sentence of the change, from the words his own page says it in. */
function swapWords(answer: SwapAnswer): Pick<Told, "headline" | "detail"> {
  const words = helpWords(answer);
  if (words === null)
    return { headline: answer.reasons[0] ?? "We can't tell what this would change." };
  const { line, points, span, under } = words;
  const headline = points === null ? `${line}.` : `${line}: ${points}, ${span ?? ""}.`;
  return under === null ? { headline } : { headline, detail: under };
}

async function drop(out: FoundName, into: FoundName, place: AskPlace): Promise<Told> {
  const league = lastLeague(place);
  if (league === null) return NO_LEAGUE;
  const cant = notHere(league);
  if (cant !== null) return cant;
  const { loadSwap } = await import("../player/load-swap");
  const { fetch, serverUrl, token, platform, leagueId } = league;
  const whose = { fetch, serverUrl, token, platform, storage: place.store };
  const got = await loadSwap(
    whose,
    leagueId,
    askedAs(into, league),
    undefined,
    askedAs(out, league),
  );
  const rows = [
    { player: into, note: "Add" },
    { player: out, note: "Drop" },
  ];
  const go =
    got === null
      ? { label: "Open Waivers", href: leaguePage("waivers") }
      : hisView(got.add.playerId, into.name);
  if (got === null) return { ...failed(undefined, go, rows), ...inLeague(league) };
  const next = [...bestFree(into.position), ...hisNews(into.name, into.position)];
  return { ...swapWords(got), rows, next, ...inLeague(league), go };
}

/** Where he is, in one sentence. */
function whereWords(answer: PlayerAnswer): Pick<Told, "headline" | "detail"> {
  const { name } = answer.player;
  if (answer.status === "yours") return { headline: `${name} is on your team.` };
  if (answer.status === "taken")
    return { headline: `${name} is on ${answer.owner ?? "another team"}.` };
  const [how] = howToAdd(answer.addable, name);
  return {
    headline: `${name} is free in your league.`,
    ...(how === undefined ? {} : { detail: `${how.full ?? how.short}.` }),
  };
}

async function owner(who: FoundName, place: AskPlace): Promise<Told> {
  const league = lastLeague(place);
  if (league === null) return NO_LEAGUE;
  const cant = notHere(league);
  if (cant !== null) return cant;
  const waivers = { label: "Open Waivers", href: leaguePage("waivers") };
  const got = await findPlayer(league, askedAs(who, league));
  const about = inLeague(league);
  if (got.kind === "nobody") {
    const headline = "No player by that name in your league's numbers.";
    return { headline, rows: [plainRow(who)], ...about, go: waivers };
  }
  if (got.kind !== "one") {
    const message = got.kind === "failed" ? got.message : undefined;
    return { ...failed(message, waivers, [plainRow(who)]), ...about };
  }
  const { player } = got.answer;
  return {
    ...whereWords(got.answer),
    rows: [plainRow(who)],
    next: [
      whenPlays(who.name, who.position),
      ...(got.answer.status === "free" ? bestFree(who.position) : []),
    ],
    ...about,
    go: hisView(player.playerId, player.name),
  };
}

/** The ids among these that are on the person's own team: they are offered first where a name
 * fits several. */
export async function yoursAmong(
  players: readonly FoundName[],
  place: AskPlace,
): Promise<ReadonlySet<string>> {
  const league = lastLeague(place);
  if (league === null || league.platform === "yahoo") return new Set();
  const { fetch, serverUrl, token, platform, leagueId, username } = league;
  const of = { fetch, serverUrl, token, platform, leagueId };
  const owners = await loadOwners(
    username === null ? of : { ...of, user: username },
    players.map((one) => one.playerId),
  );
  return new Set([...owners].flatMap(([id, one]) => (one.status === "yours" ? [id] : [])));
}

/** "…: Marvin Mims Jr..": a name that ends in a full stop needs no other. */
const oneStop = (told: Told): Told => ({ ...told, headline: told.headline.replace(/\.\.$/, ".") });

/** Never throws: a read that fails is an answer that says so. */
export const answerTo = async (question: Settled, place: AskPlace): Promise<Told> =>
  oneStop(await answered(question, place));

async function answered(question: Settled, place: AskPlace): Promise<Told> {
  try {
    if (question.kind === "start") return await start(question.who, place);
    if (question.kind === "trade") return await trade(question.give, question.get, place);
    if (question.kind === "drop") return await drop(question.drop, question.add, place);
    if (question.kind === "owner") return await owner(question.who, place);
    const more = await import("./answers-more");
    if (question.kind === "player") return await more.player(question.who, question.about, place);
    if (question.kind === "free") return await more.free(question.position, place);
    if (question.kind === "news") return await more.news(question.who, place);
    return await more.game(place);
  } catch {
    return failed(undefined, { label: "Open League", href: LEAGUE });
  }
}
