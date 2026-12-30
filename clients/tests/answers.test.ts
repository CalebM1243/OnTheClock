/** Each kind of answer is the page's own: the same address, the same words (issue #3109). */
import { beforeEach, describe, expect, it } from "vitest";

import { confidenceLine, verdictWords } from "../src/league/trade-words";
import { readKept } from "../src/league/trade-kept";
import { helpWords } from "../src/player/help-words";
import { answerTo, type AskPlace, type Settled } from "../src/site/answers";
import { verdict } from "../src/start/words";
import { takeTrade } from "../src/tradecheck/carry";
import { verdict as checkVerdict } from "../src/tradecheck/load";
import { LEAGUE, MEN, askAnswer } from "./e2e/ask-fixture.mjs";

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
  const place: AskPlace = { store: localStorage, tab: sessionStorage, fetch, serverUrl: SITE };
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
    expect(asked).toHaveLength(1);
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
