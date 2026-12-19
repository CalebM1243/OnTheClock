import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { RegressionCardOut, RegressionFlagOut } from "../src/core/api.gen";
import type { LeagueFetch } from "../src/league/load";
import { SellHigh, inTen, restWords } from "../src/league/SellHigh";
import { loadRegression, looksLikeRegression } from "../src/league/regression-load";

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const LEAGUE = "1180208371531350016";
const BASE = "https://example.test";

function flag(over: Partial<RegressionFlagOut>): RegressionFlagOut {
  return {
    kind: "sell",
    playerId: "1",
    name: "Hot Back",
    position: "RB",
    nflTeam: "KC",
    team: 1,
    teamName: "Team 1",
    games: 5,
    pointsPerGame: 15,
    formPerGame: 11.2,
    restOfSeason: -38,
    ...over,
  };
}

const CARD: RegressionCardOut = {
  week: 6,
  weeksLeft: 9,
  tradeDeadline: 11,
  pastDeadline: false,
  prior: "preseason",
  gap: 2,
  sell: [flag({})],
  buy: [
    flag({
      kind: "buy",
      playerId: "2",
      name: "Cold Wideout",
      teamName: "Rivals",
      team: 2,
      pointsPerGame: 6,
      formPerGame: 9,
      restOfSeason: 27,
    }),
  ],
  measured: {
    sell: { edgeLow: 2.18, edgeHigh: 2.9, hit: 0.81 },
    buy: { edgeLow: 1.02, edgeHigh: 2.71, hit: 0.65 },
  },
  readAt: "2026-10-14T12:00:00Z",
};

function answer(status: number, body: unknown = {}) {
  return { status, json: () => Promise.resolve(body) };
}

describe("sell high / buy low", () => {
  it("asks the regression route with the user and key", async () => {
    const urls: string[] = [];
    const fetch: LeagueFetch = (url, init) => {
      urls.push(`${url} ${init.headers.Authorization}`);
      return Promise.resolve(answer(200, CARD));
    };
    expect((await loadRegression(fetch, BASE, TOKEN, LEAGUE, " me_user ")).kind).toBe("ok");
    expect(urls).toEqual([
      `${BASE}/api/v1/sleeper/leagues/${LEAGUE}/regression?user=me_user Bearer ${TOKEN}`,
    ]);
  });

  it("explains each way it can fail", async () => {
    const give =
      (status: number, body: unknown = {}): LeagueFetch =>
      () =>
        Promise.resolve(answer(status, body));
    const read = (status: number, body?: unknown) =>
      loadRegression(give(status, body), BASE, TOKEN, LEAGUE, "me");
    expect(await read(401)).toMatchObject({ kind: "needs-key" });
    expect(await read(409)).toMatchObject({ kind: "not-yet", message: /week 5/ });
    expect(await read(404)).toMatchObject({ kind: "problem" });
    expect(await read(200, { week: 1 })).toMatchObject({ kind: "problem" });
    const offline: LeagueFetch = () => Promise.reject(new Error("offline"));
    expect(await loadRegression(offline, BASE, TOKEN, LEAGUE, "me")).toMatchObject({
      kind: "problem",
    });
    expect(looksLikeRegression(CARD)).toBe(true);
    expect(looksLikeRegression(null)).toBe(false);
    expect(looksLikeRegression({ ...CARD, sell: [{ kind: "x" }] })).toBe(false);
  });

  it("words the numbers", () => {
    expect(inTen(0.81)).toBe("8 in 10");
    expect(inTen(2)).toBe("10 in 10");
    expect(inTen(-1)).toBe("0 in 10");
    expect(restWords(-38.4, 9)).toBe("about 38 points over the 9 weeks left");
    expect(restWords(5, 1)).toBe("about 5 points over this week");
    expect(restWords(5, 0)).toMatch(/no regular-season weeks/);
  });

  it("lists sells and buys with both numbers and the measured gain", async () => {
    const fetch: LeagueFetch = () => Promise.resolve(answer(200, CARD));
    render(
      <SellHigh serverUrl={BASE} fetch={fetch} token={TOKEN} leagueId={LEAGUE} username="me" />,
    );
    expect(await screen.findByText("Hot Back")).toBeTruthy();
    expect(screen.getByText("Cold Wideout")).toBeTruthy();
    expect(screen.getByText(/May give back about 38 points over the 9 weeks left/)).toBeTruthy();
    expect(screen.getByText(/May add about 27 points/)).toBeTruthy();
    expect(screen.getByText(/8 in 10 flagged players scored less/)).toBeTruthy();
    expect(screen.queryByText(/trade deadline/)).toBeNull();
    expect(screen.queryByText(/stands in/)).toBeNull();
  });

  it("warns when the deadline passed or the prior is a stand-in, and says when nothing is flagged", async () => {
    const card = { ...CARD, pastDeadline: true, prior: "current" as const, sell: [], buy: [] };
    const fetch: LeagueFetch = () => Promise.resolve(answer(200, card));
    render(
      <SellHigh serverUrl={BASE} fetch={fetch} token={TOKEN} leagueId={LEAGUE} username="me" />,
    );
    expect(await screen.findByText(/trade deadline \(week 11\) has passed/)).toBeTruthy();
    expect(screen.getByText(/stands in/)).toBeTruthy();
    expect(screen.getByText(/None of your players/)).toBeTruthy();
    expect(screen.getByText(/No rival's player/)).toBeTruthy();
  });

  it("offers a retry after a problem", async () => {
    let calls = 0;
    const fetch: LeagueFetch = () => {
      calls += 1;
      return Promise.resolve(calls === 1 ? answer(500) : answer(200, CARD));
    };
    render(
      <SellHigh serverUrl={BASE} fetch={fetch} token={TOKEN} leagueId={LEAGUE} username="me" />,
    );
    fireEvent.click(await screen.findByText("Try again"));
    expect(await screen.findByText("Hot Back")).toBeTruthy();
  });
});
