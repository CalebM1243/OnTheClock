/** A finished league's Lineup, Waivers and Trades pages say what the server says: the
 * season is over (issue #961). Every other 409 keeps the page's own text. */
import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { Lineup } from "../src/league/Lineup";
import { TradeAnalyzer } from "../src/league/TradeAnalyzer";
import { LINEUP_409, loadLineup } from "../src/league/lineup-load";
import { ESPN_REOPEN, loadAdvice, loadEspnAdvice, type LeagueFetch } from "../src/league/load";
import { SEASON_OVER_START, seasonOverOf, seasonOverSentence } from "../src/league/season-over";
import { loadTradeLeague } from "../src/league/trade-load";

afterEach(cleanup);

const SERVER = "https://ontheclock.example";
const TOKEN = "league-token-0123456789";
const LEAGUE = "1180208371531350016";
const OVER = "This league's season ended after week 17. The look-back tabs still work.";
const REGULAR = "Waiver advice is for leagues in the regular season.";

const answer = (status: number, body: unknown = {}) => ({
  status,
  json: () => Promise.resolve(body),
});
const server =
  (status: number, body: unknown): LeagueFetch =>
  () =>
    Promise.resolve(answer(status, body));

describe("the server's season-over sentence", () => {
  it("is recognised by its start and nothing else", () => {
    expect(SEASON_OVER_START).toBe("This league's season ended after week");
    expect(seasonOverSentence({ detail: OVER })).toBe(OVER);
    expect(seasonOverSentence({ detail: REGULAR })).toBeNull();
    expect(seasonOverSentence({ detail: 5 })).toBeNull();
    expect(seasonOverSentence(null)).toBeNull();
    expect(seasonOverSentence({})).toBeNull();
  });

  it("is plain text, capped to a short length", () => {
    const long = `${SEASON_OVER_START} 17.\u0007<b>x</b>${"y".repeat(500)}`;
    const said = seasonOverSentence({ detail: long }) ?? "";
    expect(said.length).toBeLessThanOrEqual(200);
    expect(said).not.toContain("\u0007");
  });

  it("only looks inside a 409, and never throws", async () => {
    expect(await seasonOverOf(answer(200, { detail: OVER }))).toBeNull();
    expect(await seasonOverOf(answer(409, { detail: OVER }))).toBe(OVER);
    const broken = { status: 409, json: () => Promise.reject(new Error("not json")) };
    expect(await seasonOverOf(broken)).toBeNull();
  });
});

describe("the loaders", () => {
  it.each(["sleeper", "espn"] as const)("Lineup (%s) gives the sentence as a notice", async (p) => {
    const got = await loadLineup(server(409, { detail: OVER }), SERVER, TOKEN, p, LEAGUE, "me");
    expect(got).toEqual({ kind: "stale", message: OVER, over: true });
  });

  it("Lineup keeps its other 409 texts", async () => {
    const sleeper = await loadLineup(
      server(409, { detail: REGULAR }),
      SERVER,
      TOKEN,
      "sleeper",
      LEAGUE,
      "me",
    );
    expect(sleeper).toEqual({ kind: "problem", message: LINEUP_409 });
    const espn = await loadLineup(server(409, {}), SERVER, TOKEN, "espn", LEAGUE, null);
    expect(espn).toEqual({ kind: "stale", message: ESPN_REOPEN });
  });

  it("Waivers (Sleeper and ESPN) give the sentence; other 409s keep their text", async () => {
    const f = server(409, { detail: OVER });
    expect(await loadAdvice(f, SERVER, TOKEN, LEAGUE, "me")).toEqual({
      kind: "stale",
      message: OVER,
      over: true,
    });
    expect(await loadEspnAdvice(f, SERVER, TOKEN, LEAGUE)).toEqual({
      kind: "stale",
      message: OVER,
      over: true,
    });
    const other = server(409, { detail: REGULAR });
    expect(await loadAdvice(other, SERVER, TOKEN, LEAGUE, "me")).toEqual({
      kind: "problem",
      message: REGULAR,
    });
    expect(await loadEspnAdvice(other, SERVER, TOKEN, LEAGUE)).toEqual({
      kind: "stale",
      message: ESPN_REOPEN,
    });
  });

  it("Trades (Sleeper and ESPN) give the sentence; other 409s keep their text", async () => {
    for (const p of ["sleeper", "espn"] as const) {
      const got = await loadTradeLeague(
        server(409, { detail: OVER }),
        SERVER,
        TOKEN,
        p,
        LEAGUE,
        null,
      );
      expect(got).toEqual({ kind: "over", message: OVER });
      const other = await loadTradeLeague(server(409, {}), SERVER, TOKEN, p, LEAGUE, null);
      expect(other).toEqual({
        kind: "problem",
        message: "Trades are analyzed during the regular season.",
      });
    }
  });
});

describe("the pages", () => {
  it.each(["sleeper", "espn"] as const)("Lineup (%s): a notice, no alert, no button", async (p) => {
    const { container } = render(
      <Lineup
        serverUrl={SERVER}
        fetch={server(409, { detail: OVER })}
        token={TOKEN}
        platform={p}
        leagueId={LEAGUE}
        username={p === "sleeper" ? "me" : null}
        now={() => 0}
      />,
    );
    await waitFor(() => screen.getByText(OVER));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
    expect(container.textContent).not.toContain("open the league on ESPN");
    expect(container.querySelector(".otd-problem")).toBeNull();
  });

  it.each(["sleeper", "espn"] as const)("Trades (%s): a notice, no alert, no button", async (p) => {
    const { container } = render(
      <TradeAnalyzer
        serverUrl={SERVER}
        fetch={server(409, { detail: OVER })}
        token={TOKEN}
        platform={p}
        leagueId={LEAGUE}
        username={null}
      />,
    );
    await waitFor(() => screen.getByText(OVER));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
    expect(container.querySelector(".otd-problem")).toBeNull();
  });
});
