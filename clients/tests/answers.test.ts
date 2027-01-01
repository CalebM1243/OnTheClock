/** Each kind of answer is the page's own: the same address, the same words (issue #3109). */
import { browserStore } from "../src/site/browser-store";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { FreePlayersAnswer } from "../src/core/api.gen";
import { inOrder, ORDER_KEPT, pointsIn, takeTabWish } from "../src/league/free-groups";
import { forgetFree } from "../src/league/free-load";
import { keptLineup } from "../src/league/kept";
import { leadOf, oddsSentence, resultText } from "../src/league/matchup-words";
import { confidenceLine, verdictWords } from "../src/league/trade-words";
import { readKept } from "../src/league/trade-kept";
import { helpWords } from "../src/player/help-words";
import type { AskPlace } from "../src/site/answer-parts";
import { answerTo, type Settled } from "../src/site/answers";
import { readQuestion } from "../src/site/ask";
import { examples } from "../src/site/ask-examples";
import { keepEspnLeagues } from "../src/site/espn-names";
import { nameFinder } from "../src/site/find-names";
import { keepChoice } from "../src/site/keep-choice";
import { verdict } from "../src/start/words";
import { takeTrade } from "../src/tradecheck/carry";
import { verdict as checkVerdict } from "../src/tradecheck/load";
import { LEAGUE, MEN, askAnswer, lineup } from "./e2e/ask-fixture.mjs";

const SITE = "https://site.test";
type Reply = (url: URL, body: string | null) => unknown;

/** A browser and a server: `reply` first, then the made-up league; `null` there is a 503. */
function world(reply: Reply = () => undefined) {
  const asked: { readonly url: URL; readonly body: string | null }[] = [];
  const fetch: AskPlace["fetch"] = (input, init) => {
    const url = new URL(input instanceof Request ? input.url : input);
    const body = typeof init?.body === "string" ? init.body : null;
    asked.push({ url, body });
    const own = reply(url, body);
    const got = own === undefined ? askAnswer(url.href, body) : own;
    return Promise.resolve(got === null ? new Response("{}", { status: 503 }) : Response.json(got));
  };
  const place: AskPlace = { store: browserStore(), tab: sessionStorage, fetch, serverUrl: SITE };
  const got = async (question: Settled) => answerTo(question, place);
  const paths = (): string[] => asked.map(({ url }) => url.pathname);
  return { got, asked, paths, place };
}

const keep = (key: string, value: unknown): void =>
  localStorage.setItem(key, typeof value === "string" ? value : JSON.stringify(value));
const { gibbs, bijan, kittle, pacheco, tuten, aj } = MEN;
/** What the made-up server says to an address, for the page's own words over it. */
const said = (path: string, body: string | null = null): never =>
  askAnswer(`${SITE}/api/v1${path}`, body) as never;

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  keep("ontheclock.dashboard.v1", { token: "k".repeat(24), draftId: null, slots: {} });
  keep("ontheclock.league.v1", { leagueId: LEAGUE, username: "someone", name: "Office League" });
});

describe("who to start", () => {
  it("is Who to start's own sentence and numbers, in the server's order", async () => {
    const told = await world().got({ kind: "start", who: [kittle, gibbs] });
    const page = said(`/start?players=${kittle.playerId},${gibbs.playerId}`) as {
      players: Parameters<typeof verdict>[0];
    };
    expect({ headline: told.headline, detail: told.detail }).toEqual(verdict(page.players));
    expect(told.rows.map((row) => [row.player.name, row.points])).toEqual([
      ["Jahmyr Gibbs", "19.4"],
      ["George Kittle", "12.1"],
    ]);
    expect(told.go.href).toContain(kittle.playerId);
    expect(told.go.href).toMatch(/^\/app\/start\/\?/);
  });

  it("takes four", async () => {
    const { got, asked } = world();
    const told = await got({ kind: "start", who: [gibbs, bijan, kittle, aj] });
    expect(told.rows).toHaveLength(4);
    expect(asked.filter(({ url }) => url.pathname.endsWith("/start"))).toHaveLength(1);
  });

  it("says the page's words where the week isn't open", async () => {
    const message = "The season is over.";
    const closed = { week: null, message, asOf: null, rainPending: false, players: [] };
    const told = await world(() => closed).got({ kind: "start", who: [gibbs, bijan] });
    expect(told.headline).toBe(message);
    expect(told.rows).toHaveLength(2);
  });

  it("asks for a sign-in where the server does", async () => {
    const place = world().place;
    const refused: AskPlace = {
      ...place,
      fetch: () => Promise.resolve(new Response("{}", { status: 401 })),
    };
    const told = await answerTo({ kind: "start", who: [gibbs, bijan] }, refused);
    expect(told.headline).toBe("Sign in to see the answer.");
  });
});

describe("the league's own settings", () => {
  const half = {
    ...{ teams: 10, leagueTeams: 10, scoring: "half", passTd: 6, tePremium: 0.5, slot: 3 },
    ...{ lineup: "1qb", flex: 1, bench: 6, kicker: false, draftType: "snake", budget: 200 },
  };
  const ask: Settled = { kind: "start", who: [gibbs, bijan] };
  const startUrl = (asked: ReturnType<typeof world>["asked"]): URLSearchParams | undefined =>
    asked.find(({ url }) => url.pathname.endsWith("/start"))?.url.searchParams;

  it("score the answer where the League page only kept the league's name", async () => {
    const { got, asked } = world((url) =>
      url.pathname.includes("/keepers/sleeper/")
        ? { league: half, leagueName: "Office League", players: [] }
        : undefined,
    );
    const told = await got(ask);
    expect(startUrl(asked)?.get("scoring")).toBe("half");
    expect(startUrl(asked)?.get("passTd")).toBe("6");
    expect(told.league).toBe("Office League");
    // Read for the answer, never saved over what the person has.
    expect(Object.keys(localStorage).sort()).toEqual([
      "ontheclock.dashboard.v1",
      "ontheclock.league.v1",
    ]);
  });

  it("left unread, the answer names no league", async () => {
    const { got, asked } = world();
    expect((await got(ask)).league).toBeUndefined();
    expect(startUrl(asked)?.get("scoring")).toBe("ppr");
  });
});

describe("a trade", () => {
  const trade: Settled = { kind: "trade", give: [gibbs], get: [bijan, kittle] };

  it("between two teams of the league is Trades' own verdict, and fills Trades in", async () => {
    const { got, asked } = world();
    const told = await got(trade);
    const { body } = asked.find(({ url }) => url.pathname.endsWith("/trade-analysis")) ?? {};
    const page = said("/trade-analysis", body ?? null) as Parameters<typeof confidenceLine>[0];
    const mine = page.sides[0];
    expect(told.headline).toContain(verdictWords(mine?.value ?? 0));
    expect(told.headline).toContain("+3.2 points a week");
    expect(told.detail).toBe(confidenceLine(page, "1"));
    expect(told.league).toBe("Office League");
    told.go.before?.();
    expect(readKept(sessionStorage, `sleeper:${LEAGUE}`)).toMatchObject({
      teamA: "1",
      teamB: "2",
      givesA: [gibbs.playerId],
      givesB: [bijan.playerId, kittle.playerId],
      checked: true,
    });
  });

  it("is Trade check's where a man is on neither team, both sides carried over", async () => {
    const checked = { change: 12, weeksCounted: 4, give: [], get: [] };
    const { got } = world((url) => (url.pathname.endsWith("/trade-check") ? checked : undefined));
    const told = await got({ kind: "trade", give: [gibbs], get: [tuten] });
    expect(told.headline).toBe(`${checkVerdict(12, 4)}.`);
    expect(told.league).toBeUndefined();
    told.go.before?.();
    const carried = takeTrade(localStorage);
    expect(carried.give.map((p) => p.name)).toEqual(["Jahmyr Gibbs"]);
    expect(carried.get.map((p) => p.name)).toEqual(["Bhayshul Tuten"]);
  });

  it("needs no league", async () => {
    localStorage.removeItem("ontheclock.league.v1");
    const { got, paths } = world(() => ({ change: 0, weeksCounted: 4, give: [], get: [] }));
    const told = await got(trade);
    expect(told.go.label).toBe("Open Trade values");
    expect(paths().some((path) => path.endsWith("/trade-league"))).toBe(false);
  });
});

describe("one player for another", () => {
  it("is the words of his own page, for the man named to drop", async () => {
    const { got, asked } = world();
    const told = await got({ kind: "drop", drop: pacheco, add: tuten });
    const words = helpWords(said(`/swap?add=${tuten.playerId}&drop=${pacheco.playerId}`));
    expect(told.headline).toBe(`${words?.line}: ${words?.points}, ${words?.span}.`);
    expect(told.detail).toBe(words?.under);
    const swap = asked.find(({ url }) => url.pathname.endsWith("/swap"))?.url.searchParams;
    expect([swap?.get("add"), swap?.get("drop")]).toEqual([tuten.playerId, pacheco.playerId]);
    expect(told.go.href).toBe(`/app/league/#waivers/p/${tuten.playerId}`);
  });
});

describe("who has him", () => {
  it.each([
    [gibbs, "Jahmyr Gibbs is on your team."],
    [bijan, "Bijan Robinson is on Gridiron Gurus."],
    [tuten, "Bhayshul Tuten is free in your league."],
  ])("%s", async (who, headline) => {
    const told = await world().got({ kind: "owner", who });
    expect(told.headline).toBe(headline);
  });
});

describe("one player", () => {
  it.each([
    [gibbs, "all", "Jahmyr Gibbs: 19.4 points this week.", "On your team."],
    [bijan, "health", "Bijan Robinson: Questionable, ankle.", "On Gridiron Gurus."],
    [gibbs, "health", "No injury listed for Jahmyr Gibbs.", "On your team."],
    [bijan, "bye", "Bijan Robinson's bye was week 8.", "Questionable. On Gridiron Gurus."],
  ] as const)("$0.name, $1", async (who, about, headline, detail) => {
    const told = await world().got({ kind: "player", who, about });
    expect([told.headline, told.detail]).toEqual([headline, detail]);
    expect(told.go.href).toBe(`/app/league/#waivers/p/${who.playerId}`);
  });

  it("says when he plays", async () => {
    const told = await world().got({ kind: "player", who: tuten, about: "game" });
    expect(told.headline).toMatch(/^Bhayshul Tuten: vs CHI, \w{3} \d+:\d\d [AP]M\.$/);
  });

  it("needs no league: his season then", async () => {
    localStorage.removeItem("ontheclock.league.v1");
    const own = said(`/players/${gibbs.playerId}`) as object;
    const season = { games: 14, perGame: 20.1, points: 281, rank: 2, ranked: 90 };
    const who = { name: "Jahmyr Gibbs", position: "RB", team: "DET" };
    const { got } = world(() => ({ ...own, ahead: null, status: null, season, who }));
    const told = await got({ kind: "player", who: gibbs, about: "all" });
    expect(told.headline).toBe("Jahmyr Gibbs: RB2 this season, 20.1 a game.");
    expect(told.league).toBeUndefined();
  });
});

describe("what the saved ESPN league showed", () => {
  it("says why someone can't be added, not that we can't tell", async () => {
    const swap = said(`/swap?add=${tuten.playerId}&drop=${pacheco.playerId}`) as object;
    const reasons = ["Bhayshul Tuten is on Team 6, so he can't be added."];
    const reply: Reply = (url) =>
      url.pathname.endsWith("/swap")
        ? { ...swap, allowed: false, reasons, gain: null, owner: "Team 6" }
        : undefined;
    const told = await world(reply).got({ kind: "drop", drop: pacheco, add: tuten });
    expect(told.headline).toBe(reasons[0]);
  });

  it("gives his place at his position when the answer doesn't name one", async () => {
    localStorage.removeItem("ontheclock.league.v1");
    const own = said(`/players/${gibbs.playerId}`) as object;
    const season = { games: 10, perGame: 9.5, points: 95, rank: 31, ranked: 90 };
    const who = { playerId: "9001", name: "Some Receiver", position: "WR", team: "KC" };
    const { got } = world(() => ({ ...own, ahead: null, status: null, season, who: null }));
    const told = await got({ kind: "player", who, about: "all" });
    expect(told.headline).toBe("Some Receiver: WR31 this season, 9.5 a game.");
  });
});

describe("what real leagues showed", () => {
  const texans = { playerId: "HOU", name: "Houston Texans", position: "DEF", team: "HOU" };

  it("says no number for a man whose game has started", async () => {
    const page = said(`/start?players=${gibbs.playerId},${bijan.playerId}`) as {
      players: object[];
    };
    const players = page.players.map((one, i) =>
      i === 1 ? { ...one, why: "started", projected: 0 } : one,
    );
    const reply: Reply = (url) =>
      url.pathname.endsWith("/start") ? { ...page, players } : undefined;
    const told = await world(reply).got({ kind: "start", who: [gibbs, bijan] });
    expect(told.rows.map((row) => row.points)).toEqual(["19.4", "–"]);
  });

  it("says a man is out once", async () => {
    const his = said(`/players/${MEN.chaseB.playerId}`) as {
      ahead: { player: object; weeks: object[] };
      matchup: object;
    };
    const player = { ...his.ahead.player, injury: "Out", projected: 0 };
    const weeks = his.ahead.weeks.map((one) => ({ ...one, points: 0 }));
    const view = { ...his, ahead: { ...his.ahead, player, weeks } };
    const reply: Reply = (url) =>
      url.pathname.endsWith(`/players/${MEN.chaseB.playerId}`) ? view : undefined;
    const told = await world(reply).got({ kind: "player", who: MEN.chaseB, about: "all" });
    expect(told.headline).toMatch(/^Chase Brown: Out/);
    expect(told.detail).toBe("Free in your league.");
  });

  it("ends a name with a full stop only once", async () => {
    const list = said("/free?position=RB") as FreePlayersAnswer;
    const players = list.players.map((row) => ({
      ...row,
      player: { ...row.player, name: "Marvin Mims Jr." },
    }));
    forgetFree();
    const reply: Reply = (url) =>
      url.pathname.endsWith("/free") ? { ...list, players } : undefined;
    const told = await world(reply).got({ kind: "free", position: "RB" });
    expect(told.headline).toBe("Best free running back: Marvin Mims Jr.");
  });

  it("says a league without the spot has none to add", async () => {
    forgetFree();
    const list = said("/free?position=K") as FreePlayersAnswer;
    const reply: Reply = (url) =>
      url.pathname.endsWith("/free") ? { ...list, players: [], positions: ["RB"] } : undefined;
    const told = await world(reply).got({ kind: "free", position: "K" });
    expect(told.headline).toBe("No kickers to add in your league.");
  });

  it("asks an ESPN league for a defense as ESPN names it, and offers no news of it", async () => {
    localStorage.removeItem("ontheclock.league.v1");
    keep("ontheclock.league.espn.v1", "123456");
    keep("ontheclock.league.platform.v1", "espn");
    keepEspnLeagues(localStorage, [{ id: "123456", name: "Kept League" }]);
    const owner = { player: texans, status: "free", owner: null, addable: "now", week: 15 };
    const { got, asked } = world((url) =>
      url.pathname.endsWith("/player") ? { ...owner, weeks: [] } : undefined,
    );
    const told = await got({ kind: "owner", who: texans });
    const named = asked.find(({ url }) => url.pathname.endsWith("/player"))?.url.searchParams;
    expect(named?.get("name")).toBe("Texans D/ST");
    expect(told.league).toBe("Kept League");
    expect(told.next?.[0]).toBe("When do the Houston Texans play?");
    expect(told.next?.join()).not.toContain("news");
  });
});

describe("the best free players", () => {
  const ask: Settled = { kind: "free", position: "RB" };
  const list = said("/free?position=RB") as FreePlayersAnswer;

  it.each(["week", "ahead"] as const)("are the first three of Waivers' list, by %s", async (by) => {
    forgetFree();
    keepChoice(ORDER_KEPT, by);
    const told = await world().got(ask);
    const page = inOrder(list.players, by).slice(0, 3);
    expect(told.rows.map((row) => [row.player.name, row.points])).toEqual(
      page.map((row) => [row.player.name, pointsIn(row, by).toFixed(1)]),
    );
    expect(told.headline).toBe("Best free running back: Bhayshul Tuten.");
  });

  it("open Waivers at that position, once", async () => {
    const told = await world().got(ask);
    told.go.before?.();
    expect([takeTabWish(), takeTabWish()]).toEqual(["RB", null]);
  });
});

describe("this week's game", () => {
  it("is the matchup card's: who, both numbers and the chance", async () => {
    const told = await world().got({ kind: "game" });
    expect(told.headline).toBe("You play Gridiron Gurus in week 15.");
    expect(told.detail).toBe(oddsSentence(lineup(), 0));
    expect(told.rows.map((row) => row.points)).toEqual(["109.7", "104.2"]);
  });

  it.each([
    [{ points: 88.4, opponentPoints: 80.1, left: 2, opponentLeft: 1 }, leadOf],
    [{ points: 101.2, opponentPoints: 95.4, left: 0, opponentLeft: 0 }, resultText],
  ])("says who is ahead, or won", async (scores, words) => {
    const live = { asOf: null, ended: false, known: true, rough: false, unscored: false };
    const now = { ...lineup(), live: { ...live, ...scores } };
    const told = await world(() => now).got({ kind: "game" });
    const page = words(now);
    expect(told.headline).toBe(typeof page === "string" ? page : `${page?.words}.`);
  });
});

describe("a player's news", () => {
  it("is his last two changes, newest first", async () => {
    const told = await world().got({ kind: "news", who: bijan });
    expect(told.headline).toBe("Bijan Robinson: Now Questionable, was Out.");
    expect(told.detail).toBe("Wednesday, December 16: Now listed as Out.");
  });

  it("says so where there is none", async () => {
    const told = await world().got({ kind: "news", who: gibbs });
    expect(told.headline).toBe("Jahmyr Gibbs: nothing new since Saturday.");
  });
});

describe("who to start out of season", () => {
  const closed = { week: null, message: "Closed.", asOf: null, rainPending: false, players: [] };
  const reply: Reply = (url) => (url.pathname.endsWith("/start") ? closed : undefined);
  const ask: Settled = { kind: "start", who: [gibbs, bijan] };
  afterEach(() => vi.useRealTimers());

  it.each(["2027-03-10", "2027-08-20"])("in %s is who to draft, by the Board", async (day) => {
    vi.useFakeTimers({ now: Date.parse(`${day}T12:00:00Z`), toFake: ["Date"] });
    const told = await world(reply).got(ask);
    expect(told.headline).toBe("Draft Bijan Robinson first.");
    expect(told.rows.map((row) => row.points)).toEqual(["1", "2"]);
  });

  it("in January is the page's own words", async () => {
    vi.useFakeTimers({ now: Date.parse("2027-01-20T12:00:00Z"), toFake: ["Date"] });
    expect((await world(reply).got(ask)).headline).toBe("Closed.");
  });
});

describe("what to ask next", () => {
  const find = nameFinder(
    Object.values(MEN).map((one) => [one.playerId, one.name, one.position ?? "", one.team ?? ""]),
  );
  it.each<Settled>([
    { kind: "start", who: [gibbs, bijan] },
    { kind: "drop", drop: pacheco, add: tuten },
    { kind: "owner", who: tuten },
    { kind: "player", who: gibbs, about: "all" },
    { kind: "free", position: "RB" },
    { kind: "news", who: bijan },
  ])("is always a question: $kind", async (question) => {
    const { next = [] } = await world().got(question);
    expect(next.length).toBeGreaterThan(0);
    for (const text of next) expect(readQuestion(text, find), text).not.toBeNull();
  });

  it("the empty box asks about the person's own team, from what this device kept", () => {
    const { place } = world();
    expect(examples(place, find)).toEqual([]);
    const whose = { storage: localStorage, token: "k".repeat(24), platform: "sleeper" } as const;
    const kept = keptLineup({ ...whose, leagueId: LEAGUE, username: "someone" });
    kept.keep({ kind: "ok", lineup: lineup() }, Date.now());
    const asks = examples(place, find);
    // Brown is two men's name, so both are named in full.
    expect(asks).toEqual([
      "Chase Brown or Isiah Pacheco this week?",
      "Who do I play?",
      "Best free RB",
    ]);
    expect(asks.map((text) => readQuestion(text, find)?.kind)).toEqual(["start", "game", "free"]);
  });
});

describe("when it can't be answered", () => {
  const owner: Settled = { kind: "owner", who: bijan };

  it("asks for a league first", async () => {
    localStorage.removeItem("ontheclock.league.v1");
    const { got, asked } = world();
    expect((await got(owner)).headline).toBe("Choose your league first.");
    expect((await got({ kind: "drop", drop: pacheco, add: tuten })).headline).toBe(
      "Choose your league first.",
    );
    expect(asked).toEqual([]);
  });

  it.each<Settled>([
    { kind: "start", who: [gibbs, bijan] },
    { kind: "trade", give: [gibbs], get: [bijan] },
    { kind: "drop", drop: pacheco, add: tuten },
    owner,
    { kind: "player", who: aj, about: "game" },
    { kind: "free", position: "TE" },
    { kind: "game" },
    { kind: "news", who: bijan },
  ])("says so and leads to the page: $kind", async (question) => {
    const told = await world(() => null).got(question);
    expect(told.failed).toBe(true);
    expect(told.headline).not.toBe("");
    expect(told.go.href).toMatch(/^\/app\//);
  });

  it("never throws", async () => {
    const broken: AskPlace = {
      ...world().place,
      fetch: () => Promise.reject(new TypeError("offline")),
    };
    expect((await answerTo(owner, broken)).failed).toBe(true);
  });
});
