/**
 * The other half of the answers in search (issue #3109): a player's week, the best free
 * players, the person's own game and what is new about a player. Loaded with the first of
 * these questions. As in answers.ts: the page's own address and the page's own words.
 */
import type { LineupOut, PlayerView, TodayOut } from "../core/api.gen";
import { loadBoard } from "../board/load";
import { injuryView } from "../core/injury";
import { bareId } from "../core/player-id";
import {
  AT_ORDER,
  inOrder,
  listOrder,
  ORDER_KEPT,
  playsWhen,
  pointsIn,
  doneWord,
  gone,
} from "../league/free-groups";
import { loadFreeKept } from "../league/free-load";
import { loadLineup } from "../league/lineup-load";
import { notReady } from "../league/load";
import {
  leadOf,
  leftLine,
  oddsSentence,
  oldScores,
  resultText,
  sideNumbers,
  stageOf,
  withRound,
} from "../league/matchup-words";
import { wishTab } from "../league/free-groups";
import { nextWeeks } from "../league/weeks";
import { playerHash } from "../player/address";
import { loadPlayer } from "../player/load";
import { against, nowWords, ownerWords, when } from "../player/now-words";
import { loadNews } from "../today/load";
import { dayTitle, nothingSince } from "../today/words";
import {
  bestFree,
  failed,
  hisNews,
  inLeague,
  lastLeague,
  leaguePage,
  LEAGUE,
  NO_LEAGUE,
  notHere,
  plainRow,
  SIGN_IN,
  tokenOf,
  whenPlays,
  type AskPlace,
  type Told,
  type ToldRow,
} from "./answer-parts";
import type { About, FreeSpot } from "./ask";
import { changeWords } from "./change-words";
import type { FoundName } from "./find-names";
import { hisPage } from "./jump-players";
import { keptChoice } from "./keep-choice";
import { boardFormat, type LeagueSetup } from "./league-setup";

// ---- One player ---------------------------------------------------------------------

const TABLED = new Set(["QB", "RB", "WR", "TE"]);

/** His view in the league it came from; without a league, his row of the season's table. */
function whereHeIs(who: FoundName, place: AskPlace, view?: PlayerView, leagueId = ""): string {
  if (view !== undefined && leagueId !== "") return LEAGUE + playerHash("waivers", view.playerId);
  if (lastLeague(place) === null && TABLED.has(who.position ?? ""))
    return `/app/player-stats/?position=${who.position}&player=${encodeURIComponent(who.playerId)}`;
  return hisPage({ ...who, platform: "sleeper" }, place.store);
}

/** "at CHI, Sun 12:00 PM"; "" where there is no game to name. */
function gameOf(view: PlayerView): string {
  const game = view.matchup;
  if (game === null || view.ahead?.week === view.byeWeek) return "";
  return [against(game), when(game.kickoff)].filter((part) => part !== "").join(", ");
}

const onBye = (view: PlayerView): boolean =>
  view.ahead !== null && view.ahead.week === view.byeWeek;

function byeWords(name: string, view: PlayerView): string {
  if (view.byeWeek === null) return `We don't know ${name}'s bye week.`;
  if (onBye(view)) return `${name} is on a bye this week.`;
  const past = view.ahead !== null && view.ahead.week > view.byeWeek;
  return `${name}'s bye ${past ? "was" : "is"} week ${view.byeWeek}.`;
}

/** What his view's tag says of him: "Questionable, ankle". */
function healthWords(name: string, view: PlayerView): string {
  const status = view.ahead?.player.injury ?? null;
  if (status === null || status === "") return `No injury listed for ${name}.`;
  const tag = injuryView(status)?.tag ?? status;
  const part =
    view.bodyPart === null || view.bodyPart === "" ? "" : `, ${view.bodyPart.toLowerCase()}`;
  return `${name}: ${tag}${part}.`;
}

/** This week's tile of his view, or, with no week ahead of him, why, or his season. */
function weekOfHis(who: FoundName, view: PlayerView): { value?: string; words: string } {
  const { name } = who;
  const { ahead } = view;
  const week = ahead?.weeks.find((one) => one.week === ahead.week);
  if (week !== undefined) {
    const { value, under } = nowWords(view, week, ahead?.player.team ?? null);
    if (onBye(view)) return { value: "Bye", words: byeWords(name, view) };
    const number = /^-?\d/.test(value);
    const note = under.length === 0 ? "" : ` ${under.join(", ")}.`;
    return number
      ? { value, words: `${name}: ${value} points this week.` }
      : { value, words: `${name}: ${value}.${note}` };
  }
  return { words: withoutWeek(who, view) };
}

/** With no week ahead of him: his season, or why there is none. */
function withoutWeek({ name, position }: FoundName, view: PlayerView): string {
  const { season } = view;
  const said = view.closed === null ? null : notReady({ detail: view.closed });
  if (season !== null && (said === null || said.mode === "over")) {
    const spot = `${view.who?.position ?? position ?? "No. "}${season.rank}`;
    return `${name}: ${spot} this season, ${season.perGame.toFixed(1)} a game.`;
  }
  return said?.message ?? `We have no numbers for ${name} this week.`;
}

function playerHeadline(who: FoundName, about: About, view: PlayerView): string {
  const { name } = who;
  const game = gameOf(view);
  if (about === "bye") return byeWords(name, view);
  if (about === "health" && view.ahead !== null) return healthWords(name, view);
  if (about === "game" && onBye(view)) return byeWords(name, view);
  if (about === "game" && game !== "") return `${name}: ${game}.`;
  return weekOfHis(who, view).words;
}

/** Under it: the tag, unless the headline has it, and whose he is. */
function besides(headline: string, view: PlayerView): string {
  const injury = injuryView(view.ahead?.player.injury);
  const tag = injury === null || headline.includes(`: ${injury.tag}`) ? null : injury.tag;
  const whose = ownerWords(view);
  return [tag, whose].filter((part) => part !== null).join(". ");
}

export async function player(who: FoundName, about: About, place: AskPlace): Promise<Told> {
  const { fetch, serverUrl, store, platform } = {
    ...place,
    platform: lastLeague(place)?.platform ?? "sleeper",
  };
  const at = { fetch, serverUrl, storage: store, token: tokenOf(place), platform, chosen: true };
  const got = await loadPlayer(at, who.playerId, undefined, true);
  const label = `Open ${who.name}`;
  if (got.kind !== "ok") {
    return failed(got.message, { label, href: whereHeIs(who, place) }, [plainRow(who)]);
  }
  const { view, leagueId } = got;
  const { value } = weekOfHis(who, view);
  const note = gameOf(view);
  const headline = playerHeadline(who, about, view);
  const under = besides(headline, view);
  const league = leagueId === "" ? null : lastLeague(place);
  return {
    headline,
    ...(under === "" ? {} : { detail: `${under}.` }),
    rows: [
      {
        player: who,
        ...(value === undefined ? {} : { points: value }),
        ...(note === "" ? {} : { note }),
      },
    ],
    next: [
      ...hisNews(who.name, who.position),
      ...(view.status === "yours" ? bestFree(who.position) : []),
    ],
    ...(league === null ? {} : inLeague(league)),
    go: { label, href: whereHeIs(who, place, view, leagueId) },
  };
}

// ---- The best free players ----------------------------------------------------------

const SHOWN = 3;
const SPOT: Readonly<Record<FreeSpot, string>> = {
  QB: "quarterback",
  RB: "running back",
  WR: "receiver",
  TE: "tight end",
  K: "kicker",
  DEF: "defense",
};

/** Many leagues start no kicker or no defense: then there are none to add. */
const nobody = (position: FreeSpot): string => `No ${SPOT[position]}s to add in your league.`;

export async function free(position: FreeSpot, place: AskPlace): Promise<Told> {
  const league = lastLeague(place);
  if (league === null) return NO_LEAGUE;
  const cant = notHere(league);
  if (cant !== null) return cant;
  const go = {
    label: "Open Waivers",
    href: leaguePage("waivers"),
    before: () => wishTab(position),
    again: true as const,
  };
  const read = await loadFreeKept(league, position);
  if (read.kind !== "ok") return { ...failed(read.message, go), ...inLeague(league) };
  const { players, weeks } = read.answer;
  const order = listOrder(read.answer, keptChoice(ORDER_KEPT, AT_ORDER, null));
  const first = inOrder(players, order).slice(0, SHOWN);
  const [best] = first;
  if (best === undefined) return { headline: nobody(position), rows: [], ...inLeague(league), go };
  const now = Date.now();
  const rows: readonly ToldRow[] = first.map((row) => {
    const plays = playsWhen(row, now);
    const done = order === "week" && gone(row);
    return {
      player: { ...row.player, name: row.player.name },
      points: done ? doneWord(row, plays) : pointsIn(row, order).toFixed(1),
      note: [row.player.team, plays].filter(Boolean).join(", "),
    };
  });
  const span = order === "week" ? "this week" : `over the ${nextWeeks(weeks)}`;
  return {
    headline: `Best free ${SPOT[position]}: ${best.player.name}.`,
    detail: `By expected points ${span}.`,
    rows,
    next: [...hisNews(best.player.name, position), whenPlays(best.player.name, position)],
    ...inLeague(league),
    go,
  };
}

// ---- This week's game ---------------------------------------------------------------

function sides(lineup: LineupOut): readonly ToldRow[] {
  const { mine, theirs } = sideNumbers(lineup, stageOf(lineup));
  const side = (id: string | undefined, name: string, { points, under }: typeof mine): ToldRow => ({
    team: Number(id ?? 0),
    player: { playerId: name, name, position: null, team: null },
    ...(points === null ? {} : { points: points.toFixed(1) }),
    note: points === null ? "" : (under ?? ""),
  });
  const you = side(lineup.teamId, lineup.team, mine);
  return lineup.opponent === null ? [you] : [you, side(lineup.opponentId, lineup.opponent, theirs)];
}

function gameWords(lineup: LineupOut): Pick<Told, "headline" | "detail"> {
  const { opponent, survive, week, noOdds } = lineup;
  // The chance as the lineup stands: This week counts the changes still to make itself.
  const odds = oddsSentence(lineup, 0);
  const old = oldScores(lineup);
  const left = [leftLine(lineup), old === null ? "" : `${old.words}.`].filter(Boolean).join(" ");
  const under = (...parts: readonly (string | null)[]): Pick<Told, "detail"> => {
    const said = parts.filter((part) => part !== null && part !== "").join(" ");
    return said === "" ? {} : { detail: said };
  };
  const result = resultText(lineup);
  if (result !== null) return { headline: withRound(lineup, result) };
  const lead = leadOf(lineup);
  if (lead !== null) return { headline: `${lead.words}.`, ...under(odds, left) };
  if (opponent !== null)
    return { headline: `You play ${opponent} in week ${week}.`, ...under(odds ?? noOdds, left) };
  if (survive && odds !== null) return { headline: odds, ...under(left) };
  return { headline: noOdds ?? `You have no opponent in week ${week}.`, ...under(left) };
}

export async function game(place: AskPlace): Promise<Told> {
  const league = lastLeague(place);
  if (league === null) return NO_LEAGUE;
  const { fetch, serverUrl, token, platform, leagueId, username } = league;
  const got = await loadLineup(fetch, serverUrl, token, platform, leagueId, username);
  const go = { label: "Open This week", href: leaguePage("week") };
  if (got.kind === "needs-key") return SIGN_IN;
  if (got.kind !== "ok") return { ...failed(got.message, go), ...inLeague(league) };
  const { lineup } = got;
  return { ...gameWords(lineup), rows: sides(lineup), ...inLeague(league), go };
}

// ---- What is new about a player -----------------------------------------------------

const CHANGES = 2;

/** His last changes, newest first, with the day and the words Player news gives them. */
function changesOf(who: FoundName, news: TodayOut) {
  return news.rows
    .filter((row) => row.playerId === who.playerId)
    .sort((a, b) => b.day.localeCompare(a.day))
    .flatMap((row) =>
      row.facts.map((fact) => ({
        day: dayTitle(row.day, news.today),
        words: changeWords(fact, row.position),
      })),
    )
    .slice(0, CHANGES);
}

export async function news(who: FoundName, place: AskPlace): Promise<Told> {
  const go = { label: "Open Player news", href: "/app/today/" };
  const got = await loadNews(place.fetch, place.serverUrl, tokenOf(place));
  if (got.kind === "needs-key") return SIGN_IN;
  if (got.kind === "problem") return failed(got.message, go, [plainRow(who)]);
  const { today, days } = got.news;
  const [last, before] = changesOf(who, got.news);
  const said = last?.words ?? nothingSince(today, days).replace(/^N/, "n");
  return {
    headline: `${who.name}: ${said}`,
    ...(before === undefined ? {} : { detail: `${before.day}: ${before.words}` }),
    rows: [last === undefined ? plainRow(who) : { player: who, note: last.day }],
    next: [whenPlays(who.name, who.position), `Who has ${who.name}?`],
    go,
  };
}

// ---- Before week 1 ------------------------------------------------------------------

/** Who to draft first: their places on the Board, for the person's own league. */
export async function draftFirst(
  who: readonly FoundName[],
  setup: LeagueSetup,
  place: AskPlace,
): Promise<Told> {
  const go = { label: "Open Board", href: "/app/board/" };
  const got = await loadBoard(place.fetch, place.serverUrl, tokenOf(place), boardFormat(setup));
  if (got.kind === "needs-key") return SIGN_IN;
  if (got.kind === "problem") return failed(got.message, go, who.map(plainRow));
  const placed = who
    .map((one) => ({
      one,
      at: got.value.players.find((row) => bareId(row.playerId) === one.playerId)?.valueRank,
    }))
    .sort((a, b) => (a.at ?? Infinity) - (b.at ?? Infinity));
  const [first] = placed;
  return {
    headline: first?.at === undefined ? "Not on the Board." : `Draft ${first.one.name} first.`,
    detail: "No games to start anyone in yet. This is their place on the Board.",
    rows: placed.map(({ one, at }) => ({
      player: one,
      points: at === undefined ? "–" : String(at),
    })),
    go,
  };
}
