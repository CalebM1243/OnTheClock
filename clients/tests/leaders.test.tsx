import { cleanup, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LeaderOut, WeekLeadersOut } from "../src/core/api.gen";
import { saveRemembered } from "../src/dashboard/remembered";
import type { LeagueFetch } from "../src/league/load";
import { cardData } from "../src/leaders/card";
import { LeadersApp, type Hash } from "../src/leaders/LeadersApp";
import { leaguePath, loadLeaders, plainPath, UNREAD, type Asked } from "../src/leaders/load";
import { SCORES_LATER } from "../src/league/before-start";
import { comparison, heading, holder, under, weekFromHash, weekHash } from "../src/leaders/words";
import { DEFAULT_SETUP, saveSetup, type Source } from "../src/site/league-setup";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const SERVER = "https://otc.example";
const LEAGUE = "1180208371531350016";

const man = (over: Partial<LeaderOut>): LeaderOut => ({
  playerId: "1",
  name: "Al Arm",
  position: "QB",
  team: "BUF",
  opponent: "MIA",
  points: 31.42,
  line: "300 yards",
  status: null,
  owner: null,
  ...over,
});

const WEEK: WeekLeadersOut = {
  unread: false,
  season: 2026,
  week: 5,
  latest: 7,
  soFar: false,
  positions: [{ position: "QB", players: [man({})] }],
  best: [
    { slot: "QB", player: man({}) },
    { slot: "K", player: null },
  ],
  total: 31.42,
  yours: null,
};

function memory() {
  const data = new Map<string, string>();
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    removeItem: (key: string) => void data.delete(key),
  };
}

function signedIn(source: Source = { kind: "typed" }) {
  const storage = memory();
  saveRemembered(storage, { token: "key", draftId: null, slots: {} });
  saveSetup(storage, { ...DEFAULT_SETUP, scoring: "half", source });
  return storage;
}

const json = (body: unknown, status = 200): Response =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

/** Answers by path; anything else is not found. */
function server(answers: Record<string, () => Response>): { fetch: LeagueFetch; asked: string[] } {
  const asked: string[] = [];
  const fetch: LeagueFetch = (url) => {
    const path = url.replace(SERVER, "");
    asked.push(path);
    const found = Object.entries(answers).find(([start]) => path.startsWith(start));
    return Promise.resolve(found ? found[1]() : json({ detail: "Not found" }, 404));
  };
  return { fetch, asked };
}

const hashAt = (at: string): Hash => ({ read: () => at, watch: () => () => undefined });

const asked = (over: Partial<Asked> = {}): Asked => ({
  week: null,
  scoring: "ppr",
  source: { kind: "typed" },
  user: null,
  ...over,
});

describe("the addresses asked", () => {
  it("asks everyone's board without a league", () => {
    expect(leaguePath(asked())).toBeNull();
    expect(plainPath(asked())).toBe("/api/v1/week-leaders?scoring=ppr");
    expect(plainPath(asked({ week: 0, scoring: "std" }))).toBe(
      "/api/v1/week-leaders?week=0&scoring=std",
    );
  });

  it("asks the league's for Sleeper with a username, and for ESPN", () => {
    const sleeper = { kind: "sleeper", id: LEAGUE } as const;
    expect(leaguePath(asked({ source: sleeper }))).toBeNull();
    expect(leaguePath(asked({ source: sleeper, user: "ann b", week: 3 }))).toBe(
      `/api/v1/sleeper/leagues/${LEAGUE}/week-leaders?week=3&user=ann+b`,
    );
    expect(leaguePath(asked({ source: { kind: "espn", id: "77" } }))).toBe(
      "/api/v1/espn/leagues/77/week-leaders?",
    );
    expect(leaguePath(asked({ source: { kind: "yahoo", id: "1.l.2" } }))).toBeNull();
  });
});

describe("loadLeaders", () => {
  it("falls back to everyone's board when the league can't be read", async () => {
    const { fetch, asked: paths } = server({
      "/api/v1/espn/": () => json({ detail: "Open it once." }, 409),
      "/api/v1/week-leaders": () => json(WEEK),
    });
    const got = await loadLeaders(
      fetch,
      SERVER,
      "key",
      asked({ source: { kind: "espn", id: "7" } }),
    );
    expect(got.kind === "ok" && got.note).toContain("Your league couldn't be read");
    expect(paths).toHaveLength(2);
  });

  it("says a season not begun as it is, not as a failed read", async () => {
    const early = "Your season starts with week 1. This page opens then.";
    const { fetch } = server({
      "/api/v1/espn/": () => json({ detail: early }, 409),
      "/api/v1/week-leaders": () => json(WEEK),
    });
    const got = await loadLeaders(
      fetch,
      SERVER,
      "key",
      asked({ source: { kind: "espn", id: "7" } }),
    );
    expect(got.kind === "ok" && got.note).toBe(SCORES_LATER);
  });

  it("says a season that has ended as it is, not as a failed read", async () => {
    const over = "This league's season ended after week 17.";
    const { fetch } = server({
      "/api/v1/espn/": () => json({ detail: over }, 409),
      "/api/v1/week-leaders": () => json(WEEK),
    });
    const espn = asked({ source: { kind: "espn", id: "7" } });
    const got = await loadLeaders(fetch, SERVER, "key", espn);
    expect(got.kind === "ok" && got.note).toBe(over);
  });

  it.each(["this league hasn't drafted yet", "waiver advice is for the regular season"])(
    "says only what is missing of a league not started (%s)",
    async (detail) => {
      const { fetch } = server({
        "/api/v1/espn/": () => json({ detail }, 409),
        "/api/v1/week-leaders": () => json(WEEK),
      });
      const espn = asked({ source: { kind: "espn", id: "7" } });
      const got = await loadLeaders(fetch, SERVER, "key", espn);
      expect(got.kind === "ok" && got.note).toBe(SCORES_LATER);
    },
  );

  it("says the scores are unread", async () => {
    const { fetch } = server({
      "/api/v1/week-leaders": () => json({ ...WEEK, unread: true }),
    });
    expect(await loadLeaders(fetch, SERVER, "key", asked())).toEqual({
      kind: "problem",
      message: UNREAD,
    });
  });

  it("refuses an answer of another shape", async () => {
    const { fetch } = server({ "/api/v1/week-leaders": () => json({ season: 1 }) });
    expect((await loadLeaders(fetch, SERVER, "key", asked())).kind).toBe("problem");
  });
});

describe("the words", () => {
  it("reads and writes week addresses", () => {
    expect(weekFromHash("")).toBeNull();
    expect(weekFromHash("#week-1")).toBe(1);
    expect(weekFromHash("#week-18")).toBe(18);
    expect(weekFromHash("#week-19")).toBeNull();
    expect(weekFromHash("#season")).toBe(0);
    expect(weekHash(0)).toBe("#season");
    expect(weekHash(4)).toBe("#week-4");
  });

  it("names the week, the owner and the game", () => {
    expect(heading(WEEK)).toBe("2026 · Week 5");
    expect(heading({ ...WEEK, week: 0 })).toBe("2026 · Season so far");
    expect(holder(man({}))).toBe("");
    expect(holder(man({ status: "yours" }))).toBe("Yours");
    expect(holder(man({ status: "free" }))).toBe("Free");
    expect(holder(man({ status: "taken", owner: "The Rivals" }))).toBe("The Rivals");
    expect(under(man({}))).toBe("BUF vs MIA");
    expect(under(man({ opponent: null, team: null }))).toBe("");
  });

  it("compares your best with the week's", () => {
    expect(comparison(WEEK)).toBeNull();
    expect(comparison({ ...WEEK, yours: 148.2, total: 262.9 })).toBe(
      "Your best possible was 148.2, the week's was 262.9.",
    );
    expect(comparison({ ...WEEK, yours: 1, soFar: true })).toContain("is 1.0");
  });

  it("puts only names and points on the picture", () => {
    const data = cardData({ ...WEEK, best: [{ slot: "QB", player: man({ owner: "x" }) }] }, "half");
    expect(data.heading).toBe("Half PPR");
    expect(data.week).toBe("Week 5");
    expect(JSON.stringify(data)).not.toContain('"x"');
    expect(cardData({ ...WEEK, week: 0 }, null).week).toBe("2026 season");
    expect(cardData(WEEK, null).rows[1]).toMatchObject({ name: null, points: null });
  });
});

function show(answer: WeekLeadersOut, source?: Source, at = "") {
  const { fetch, asked: paths } = server({ "/api/v1/week-leaders": () => json(answer) });
  render(
    <LeadersApp serverUrl={SERVER} storage={signedIn(source)} fetch={fetch} hash={hashAt(at)} />,
  );
  return paths;
}

describe("the page", () => {
  it("shows the team, the leaders, the other weeks and Share", async () => {
    const paths = show(WEEK);
    await screen.findByRole("heading", { name: "2026 · Week 5" });
    expect(paths).toContain("/api/v1/week-leaders?scoring=half");
    expect(screen.getByRole("heading", { name: "The best team" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Quarterbacks" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Week before" }).getAttribute("href")).toBe("#week-4");
    expect(screen.getByRole("link", { name: "Week after" }).getAttribute("href")).toBe("#week-6");
    expect(screen.getByRole("link", { name: "Season so far" })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Share/ })).toBeTruthy();
    expect(screen.getByText("Nobody")).toBeTruthy();
  });

  it("asks for the week in the address", async () => {
    const paths = show(WEEK, undefined, "#week-1");
    await waitFor(() => expect(paths).toContain("/api/v1/week-leaders?week=1&scoring=half"));
  });

  it("offers no picture and no next week while games are on", async () => {
    show({ ...WEEK, week: 7, soFar: true });
    await screen.findByRole("heading", { name: "The best team so far" });
    expect(screen.queryByRole("button", { name: /Share/ })).toBeNull();
    expect(screen.queryByRole("link", { name: "Week after" })).toBeNull();
  });

  it("offers the way back from the season", async () => {
    show({ ...WEEK, week: 0 });
    const back = await screen.findByRole("link", { name: "Back to the week" });
    expect(back.getAttribute("href")).toBe("#week-7");
  });

  it("says when nothing has been played", async () => {
    show({ ...WEEK, week: 1, latest: 1, positions: [], best: [], total: 0 });
    await screen.findByText("No games have been played yet.");
    expect(screen.queryByRole("button", { name: /Share/ })).toBeNull();
  });

  it("says why nothing is here once, before the season", async () => {
    const empty = { ...WEEK, positions: [], best: [], total: 0 };
    const { fetch } = server({
      "/api/v1/espn/": () => json({ detail: "this league hasn't drafted yet" }, 409),
      "/api/v1/week-leaders": () => json(empty),
    });
    const storage = signedIn({ kind: "espn", id: "7" });
    render(<LeadersApp serverUrl={SERVER} storage={storage} fetch={fetch} hash={hashAt("")} />);
    await screen.findByText(SCORES_LATER);
    expect(screen.queryByText("No games have been played yet.")).toBeNull();
  });

  it("offers to try again when the scores can't be read", async () => {
    show({ ...WEEK, unread: true });
    const problem = await screen.findByRole("button", { name: /Try again/i });
    expect(within(document.body).getByText(UNREAD)).toBeTruthy();
    expect(problem).toBeTruthy();
  });

  it("works out an ESPN team's best possible from Lineup regret", async () => {
    const card = {
      season: 2026,
      mine: 3,
      moves: [],
      teams: [],
      weeksGraded: 6,
      regret: { teams: [{ team: 3, weeks: [{ week: 5, best: 148.2 }] }] },
    };
    const { fetch } = server({
      "/api/v1/espn/leagues/11/week-leaders": () => json({ ...WEEK, total: 262.9 }),
      "/api/v1/espn/leagues/11/transactions": () => json(card),
    });
    const storage = signedIn({ kind: "espn", id: "11" });
    render(<LeadersApp serverUrl={SERVER} storage={storage} fetch={fetch} hash={hashAt("")} />);
    await screen.findByText("Your best possible was 148.2, the week's was 262.9.");
  });
});
