// @vitest-environment happy-dom
import { cleanup, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { LeagueRulesAnswer } from "../src/core/api.gen";
import { BEST_BALL, PARTIAL, RulesView } from "../src/league/LeagueRules";
import { leaguePage } from "../src/league/platform-link";
import { loadRules, looksLikeRules } from "../src/league/rules-load";

const rules = (more: Partial<LeagueRulesAnswer> = {}): LeagueRulesAnswer => ({
  different: ["Two quarterbacks can start."],
  groups: [
    { title: "Passing", closed: false, rows: [{ label: "Passing touchdown", value: "6 points" }] },
    { title: "Defenders", closed: true, rows: [{ label: "Solo tackle", value: "1 point" }] },
  ],
  partial: false,
  bestBall: false,
  readAt: null,
  dates: [],
  season: 2026,
  leagueName: null,
  ...more,
});

const show = (answer: LeagueRulesAnswer, platform: "sleeper" | "espn" = "sleeper") =>
  render(<RulesView rules={answer} platform={platform} leagueId="123" />);

afterEach(cleanup);

describe("the League rules page", () => {
  it("puts what is unusual on top, then each group as a small table", () => {
    show(rules());
    expect(screen.getByRole("heading", { name: "Different from most leagues" })).toBeTruthy();
    expect(screen.getByText("Two quarterbacks can start.")).toBeTruthy();
    const passing = screen.getByRole("table", { name: "Passing" });
    expect(within(passing).getByRole("rowheader", { name: "Passing touchdown" })).toBeTruthy();
    expect(within(passing).getByRole("cell", { name: "6 points" })).toBeTruthy();
  });

  it("folds the defenders away", () => {
    show(rules());
    const summary = screen.getByRole("heading", { name: "Defenders" }).closest("summary");
    expect(summary?.closest("details")?.open).toBe(false);
  });

  it("says so when ESPN may not have sent everything, and when it was read", () => {
    show(rules({ partial: true, readAt: "2026-11-22T18:00:00Z", bestBall: true }), "espn");
    expect(screen.getByText(PARTIAL)).toBeTruthy();
    expect(screen.getByText(BEST_BALL)).toBeTruthy();
    expect(screen.getByText("Read from ESPN Nov 22, 2026.")).toBeTruthy();
    const link = screen.getByRole("link", { name: "Open the league on ESPN" });
    expect(link.getAttribute("href")).toBe("https://fantasy.espn.com/football/league?leagueId=123");
  });

  it("has a plain heading when nothing is unusual, and says when there is nothing", () => {
    show(rules({ different: [] }));
    expect(screen.getByRole("heading", { name: "Your league's rules" })).toBeTruthy();
    cleanup();
    show(rules({ different: [], groups: [] }));
    expect(screen.getByText("Sleeper didn't send this league's rules.")).toBeTruthy();
  });

  it("links only to a league id it accepts", () => {
    expect(leaguePage("sleeper", "1180208371531350016")).toBe(
      "https://sleeper.com/leagues/1180208371531350016",
    );
    expect(leaguePage("espn", "../x")).toBeNull();
    expect(leaguePage("yahoo", "461000000001")).toBeNull();
  });

  it("asks the server and refuses an answer that isn't one", async () => {
    const asked: string[] = [];
    const answering = (body: unknown) => (url: string) => {
      asked.push(url);
      return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));
    };
    const good = await loadRules(answering(rules()), "https://x.test", "key", "sleeper", "123");
    expect(good.kind).toBe("ok");
    expect(asked).toEqual(["https://x.test/api/v1/sleeper/leagues/123/rules"]);
    const bad = await loadRules(answering({}), "https://x.test", "key", "espn", "123");
    expect(bad.kind).toBe("problem");
    expect(looksLikeRules({ different: [], groups: [{}] })).toBe(false);
  });
});
