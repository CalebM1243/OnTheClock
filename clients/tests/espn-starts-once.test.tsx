/** An ESPN league in week 1 has no look-back history to show: all ten pages say they
 * start with week 1, calmly and without "Try again" or the ESPN steps (issue #1038). */
import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { DraftVsReality } from "../src/league/DraftVsReality";
import { PlayoffOdds } from "../src/league/PlayoffOdds";
import { PowerRankings } from "../src/league/PowerRankings";
import { Rivalries } from "../src/league/Rivalries";
import { Transactions } from "../src/league/Transactions";
import { loadDraftReport } from "../src/league/draft-load";
import { loadRivalries, loadTransactions, type LeagueFetch } from "../src/league/load";
import { loadPlayoffOdds } from "../src/league/oddsLoad";
import { loadPower } from "../src/league/power-load";
import { STARTS_START, startsOnceOf, startsSentence } from "../src/league/season-over";

afterEach(cleanup);

const SERVER = "https://ontheclock.example";
const TOKEN = "league-token-0123456789";
const LEAGUE = "11111111";
const SAID = "This page starts once week 1 has been played.";
const store = { getItem: () => null, setItem: () => undefined, removeItem: () => undefined };

const server =
  (status: number, body: unknown): LeagueFetch =>
  () =>
    Promise.resolve({ status, json: () => Promise.resolve(body) });
const starts = server(409, { detail: SAID });
const base = { serverUrl: SERVER, fetch: starts, token: TOKEN, platform: "espn" as const };

describe("the sentence", () => {
  it("is recognised by its start only, in a 409 only", async () => {
    expect(STARTS_START).toBe("This page starts once week");
    expect(startsSentence({ detail: SAID })).toBe(SAID);
    expect(startsSentence({ detail: "No week has been played" })).toBeNull();
    expect(startsSentence({ detail: 4 })).toBeNull();
    expect(startsSentence(null)).toBeNull();
    const ok = { status: 200, json: () => Promise.resolve({ detail: SAID }) };
    expect(await startsOnceOf(ok)).toBeNull();
    const broken = { status: 409, json: () => Promise.reject(new Error("no")) };
    expect(await startsOnceOf(broken)).toBeNull();
  });

  it("is plain text of a short length", () => {
    const said = startsSentence({ detail: `${STARTS_START} 1\u0007${"x".repeat(500)}` }) ?? "";
    expect(said.length).toBeLessThanOrEqual(200);
    expect(said).not.toContain("\u0007");
  });
});

describe("the loaders", () => {
  const waiting = { kind: "stale", message: SAID, waiting: true };
  it.each([
    ["transactions", () => loadTransactions(starts, SERVER, TOKEN, "espn", LEAGUE)],
    ["rivalries", () => loadRivalries(starts, SERVER, TOKEN, "espn", LEAGUE)],
    ["power", () => loadPower(starts, SERVER, TOKEN, "espn", LEAGUE)],
    [
      "odds",
      () =>
        loadPlayoffOdds(starts, SERVER, TOKEN, {
          platform: "espn",
          leagueId: LEAGUE,
          username: "",
        }),
    ],
    ["draft", () => loadDraftReport(starts, SERVER, TOKEN, "espn", LEAGUE)],
  ])("%s gives the sentence as a calm notice", async (_name, load) => {
    expect(await load()).toEqual(waiting);
  });

  it("keep their own words for any other 409", async () => {
    const other = server(409, { detail: "something else" });
    const got = await loadPower(other, SERVER, TOKEN, "sleeper", LEAGUE);
    expect(got).toEqual({
      kind: "problem",
      message: "No week of this league has been played yet.",
    });
    const none = await loadDraftReport(server(409, {}), SERVER, TOKEN, "espn", LEAGUE);
    expect(none.kind).toBe("problem");
  });
});

describe("the ten pages", () => {
  const noTry = async () => {
    await waitFor(() => expect(screen.getByText("Starts with week 1")).toBeTruthy());
    expect(screen.queryByText("Try again")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(document.body.textContent).not.toContain("open any page of the league");
    expect(document.body.textContent).not.toContain("open the league on ESPN");
  };

  it.each(["moves", "managers", "recap", "whatif", "regret", "luck"] as const)(
    "Transactions (%s)",
    async (as) => {
      render(<Transactions {...base} leagueId={LEAGUE} onKey={() => undefined} as={as} />);
      await noTry();
    },
  );
  it("Power rankings", async () => {
    render(<PowerRankings {...base} leagueId={LEAGUE} />);
    await noTry();
  });
  it("Playoff odds", async () => {
    render(<PlayoffOdds {...base} leagueId={LEAGUE} username="" storage={store} />);
    await noTry();
  });
  it("Rivalries", async () => {
    render(<Rivalries {...base} leagueId={LEAGUE} storage={store} />);
    await noTry();
  });
  it("Draft vs reality", async () => {
    render(<DraftVsReality {...base} leagueId={LEAGUE} onKey={() => undefined} />);
    await noTry();
  });
});
