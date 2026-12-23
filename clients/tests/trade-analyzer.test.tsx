import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type {
  TradeAnalysisOut,
  TradeIdeasOut,
  TradeLeagueOut,
  TradeSideOut,
} from "../src/core/api.gen";
import {
  TradeAnalyzer,
  confidenceLine,
  deadlineNotice,
  fraction,
  teamName,
} from "../src/league/TradeAnalyzer";
import type { LeagueFetch } from "../src/league/load";
import {
  analyzeTrade,
  loadTradeIdeas,
  loadTradeLeague,
  looksLikeAnalysis,
  looksLikeTradeLeague,
  signed,
} from "../src/league/trade-load";

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const LEAGUE = "1180208371531350016";
const SERVER = "https://ontheclock.example";

function p(id: string, name: string, position: string, rosPoints: number) {
  return { playerId: id, name, position, team: "KC", injury: null, rosPoints };
}

const TRADE_LEAGUE: TradeLeagueOut = {
  week: 9,
  weeksCounted: 6,
  projectionsAt: "2026-12-15T12:00:00Z",
  maxPlayers: 10,
  weeklySource: "sleeper",
  deadlineAt: null,
  deadlineWeek: null,
  teams: [
    {
      teamId: "1",
      label: "Little Lambs",
      mine: true,
      record: "6-2",
      reserve: [],
      players: [p("r1", "Star Back", "RB", 120), p("w1", "Wide One", "WR", 80)],
    },
    {
      teamId: "2",
      label: "Rams",
      mine: false,
      record: "3-5",
      reserve: ["w2"],
      players: [p("r2", "Other Back", "RB", 90), { ...p("w2", "Hurt Guy", "WR", 0), injury: "IR" }],
    },
  ],
};

function side(over: Partial<TradeSideOut>): TradeSideOut {
  return {
    teamId: "1",
    label: "Little Lambs",
    gives: [p("r1", "Star Back", "RB", 120)],
    gets: [p("r2", "Other Back", "RB", 90)],
    dropped: [],
    pointsGiven: 120,
    pointsGot: 90,
    pointsDelta: -30,
    lineupBefore: 600,
    lineupAfter: 570,
    lineupDelta: -30,
    value: -37.5,
    ...over,
  };
}

const ANALYSIS: TradeAnalysisOut = {
  week: 9,
  weeksCounted: 6,
  projectionsAt: null,
  sumWeight: 0.25,
  confidence: { favoured: "2", gap: 75, rate: 0.79 },
  sides: [
    side({}),
    side({
      teamId: "2",
      label: "Rams",
      gives: [p("r2", "Other Back", "RB", 90)],
      gets: [p("r1", "Star Back", "RB", 120)],
      dropped: [p("w2", "Hurt Guy", "WR", 0)],
      pointsGiven: 90,
      pointsGot: 120,
      pointsDelta: 30,
      lineupBefore: 500,
      lineupAfter: 530,
      lineupDelta: 30,
      value: 37.5,
    }),
  ],
};

function answer(status: number, body: unknown = {}) {
  return { status, json: () => Promise.resolve(body) };
}

describe("trade analyzer data", () => {
  it("formats points and team names", () => {
    expect(signed(3)).toBe("+3.0");
    expect(signed(-2.25)).toBe("-2.3");
    expect(signed(0)).toBe("0.0");
    expect(teamName(TRADE_LEAGUE.teams[0]!)).toBe("Little Lambs (you) · 6-2");
    expect(fraction(0.25)).toBe("a quarter");
    expect(fraction(0.4)).toBe("0.4 times");
    expect(confidenceLine(ANALYSIS)).toBe(
      "Rams is ahead by 75 points on this number, over 6 weeks. In real trades this lopsided, with about as many weeks left and players moving, the side ahead came out ahead 79% of the time.",
    );
    const top = { favoured: "1", gap: 140, rate: 0.55 };
    expect(confidenceLine({ ...ANALYSIS, weeksCounted: 1, confidence: top })).toContain(
      "Little Lambs is ahead by 140 points on this number, over 1 week. In real trades this lopsided",
    );
    const even = { favoured: "1", gap: 3, rate: 0.549 };
    expect(confidenceLine({ ...ANALYSIS, confidence: even })).toContain("Close to even");
  });

  it("checks the server's answers", () => {
    expect(looksLikeTradeLeague(TRADE_LEAGUE)).toBe(true);
    expect(looksLikeTradeLeague({ week: 1, weeksCounted: 2, teams: [{}] })).toBe(false);
    expect(looksLikeTradeLeague(null)).toBe(false);
    expect(looksLikeAnalysis(ANALYSIS)).toBe(true);
    expect(looksLikeAnalysis({ week: 1, sides: [] })).toBe(false);
  });

  it("reads the league with the user and the key, and maps failures", async () => {
    const seen: string[] = [];
    const ok: LeagueFetch = (url, init) => {
      seen.push(`${url} ${init.headers.Authorization ?? ""}`);
      return Promise.resolve(answer(200, TRADE_LEAGUE));
    };
    const loaded = await loadTradeLeague(ok, SERVER, TOKEN, "sleeper", LEAGUE, "me_user");
    expect(loaded.kind).toBe("ok");
    expect(seen).toEqual([
      `${SERVER}/api/v1/sleeper/leagues/${LEAGUE}/trade-league?user=me_user Bearer ${TOKEN}`,
    ]);
    const espn: string[] = [];
    await loadTradeLeague(
      (url) => {
        espn.push(url);
        return Promise.resolve(answer(404));
      },
      SERVER,
      TOKEN,
      "espn",
      "123",
      "ignored",
    );
    expect(espn).toEqual([`${SERVER}/api/v1/espn/leagues/123/trade-league`]);
    const cases: [number, string][] = [
      [401, "needs-key"],
      [404, "wasn't found"],
      [409, "regular season"],
      [429, "Wait a minute"],
      [500, "answered 500"],
    ];
    for (const [status, expected] of cases) {
      const r = await loadTradeLeague(
        () => Promise.resolve(answer(status)),
        SERVER,
        TOKEN,
        "sleeper",
        LEAGUE,
        null,
      );
      expect(
        r.kind === "needs-key" ? "needs-key" : r.kind === "problem" ? r.message : "",
      ).toContain(expected);
    }
    const odd = await loadTradeLeague(
      () => Promise.resolve(answer(200, { nope: 1 })),
      SERVER,
      TOKEN,
      "sleeper",
      LEAGUE,
      null,
    );
    expect(odd).toMatchObject({ kind: "problem" });
    const thrown = await loadTradeLeague(
      () => Promise.reject(new Error("offline")),
      SERVER,
      TOKEN,
      "sleeper",
      LEAGUE,
      null,
    );
    expect(thrown).toMatchObject({ kind: "problem", message: expect.stringContaining("reach") });
  });

  it("posts the trade and shows the server's reason for a refused one", async () => {
    const sent: { method?: string; body?: string; type?: string }[] = [];
    const trade = { teamA: "1", teamB: "2", aGives: ["r1"], bGives: ["r2"] };
    const done = await analyzeTrade(
      (_url, init) => {
        sent.push({
          ...(init.method === undefined ? {} : { method: init.method }),
          ...(init.body === undefined ? {} : { body: init.body }),
          ...(init.headers["Content-Type"] === undefined
            ? {}
            : { type: init.headers["Content-Type"] }),
        });
        return Promise.resolve(answer(200, ANALYSIS));
      },
      SERVER,
      TOKEN,
      "sleeper",
      LEAGUE,
      trade,
    );
    expect(done.kind).toBe("ok");
    expect(sent).toEqual([
      { method: "POST", body: JSON.stringify(trade), type: "application/json" },
    ]);
    const refused = await analyzeTrade(
      () => Promise.resolve(answer(422, { detail: "a player offered is not on that team" })),
      SERVER,
      TOKEN,
      "sleeper",
      LEAGUE,
      trade,
    );
    expect(refused).toEqual({ kind: "problem", message: "A player offered is not on that team." });
    const validation = await analyzeTrade(
      () => Promise.resolve(answer(422, { detail: [{ loc: ["body"] }] })),
      SERVER,
      TOKEN,
      "sleeper",
      LEAGUE,
      trade,
    );
    expect(validation).toEqual({ kind: "problem", message: "That trade can't be analyzed." });
  });
});

describe("trade analyzer page", () => {
  it("picks players, analyzes, and shows both sides", async () => {
    const posted: string[] = [];
    const fetchFn: LeagueFetch = (_url, init) => {
      if (_url.endsWith("/trade-analysis")) {
        posted.push(init.body ?? "");
        return Promise.resolve(answer(200, ANALYSIS));
      }
      return Promise.resolve(answer(200, TRADE_LEAGUE));
    };
    render(
      <TradeAnalyzer
        serverUrl={SERVER}
        fetch={fetchFn}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        username="me_user"
      />,
    );
    await screen.findByText("Trade analyzer");
    // What PlayerPoints.window() counts: the playoffs only once the regular season is over.
    expect(screen.getByText(/the playoffs,\s+once it\s+is over/)).toBeTruthy();
    const button = screen.getByRole("button", { name: "Analyze trade" });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByLabelText(/Star Back/));
    fireEvent.click(screen.getByLabelText(/Other Back/));
    expect(screen.getAllByText(/IR/).length).toBeGreaterThan(0);
    const scrolled = vi.fn();
    Element.prototype.scrollIntoView = scrolled;
    fireEvent.click(button);
    await screen.findByText("What this trade changes");
    await waitFor(() => expect(scrolled).toHaveBeenCalledWith({ block: "nearest" }));
    expect(JSON.parse(posted[0] ?? "{}")).toEqual({
      teamA: "1",
      teamB: "2",
      aGives: ["r1"],
      bGives: ["r2"],
    });
    // the two parts add up to the number above them: -30.0 and -7.5 make -37.5
    expect(screen.getByText("Best lineup -30.0, players' points -7.5")).toBeTruthy();
    expect(screen.getByText("-37.5 pts")).toBeTruthy();
    expect(screen.getByText(/shown are 71% of that sum/)).toBeTruthy();
    expect(screen.getByText(/total still runs high: about three quarters/)).toBeTruthy();
    expect(screen.getByText("Has to drop Hurt Guy to fit the roster.")).toBeTruthy();
    expect(screen.getByText(/plus a quarter of the/)).toBeTruthy();
    expect(screen.getByText(/came out ahead 79% of the time/)).toBeTruthy();
    expect(screen.queryByText(/Playoffs|Title/)).toBeNull();
    expect(screen.getByText(/Estimate, not a promise/)).toBeTruthy();
    expect(screen.getByText(/13,403 real 2025 Sleeper trades/)).toBeTruthy();
    expect(screen.getByText(/63% of the time/)).toBeTruthy();
    expect(screen.getByText(/not advice on whether to accept/)).toBeTruthy();
    expect(screen.queryByText(/gains \d+ more/)).toBeNull();
    // Changing a pick clears the old answer.
    fireEvent.click(screen.getByLabelText(/Wide One/));
    await waitFor(() => expect(screen.queryByText("What this trade changes")).toBeNull());
  });

  it.each([
    ["ESPN, passed", { deadlineAt: "2026-12-02T17:00:00Z" }, "2026-12-15T12:00:00Z", /passed/],
    ["Sleeper, passed", { deadlineWeek: 8 }, "2026-11-01T12:00:00Z", /passed/],
    [
      "Sleeper, that week",
      { deadlineWeek: 9 },
      "2026-11-01T12:00:00Z",
      /after the last game of week 9\./,
    ],
  ])("shows the trade deadline (%s), the analyzer still usable", async (_, extra, now, text) => {
    vi.setSystemTime(new Date(now));
    try {
      const fetchFn: LeagueFetch = () =>
        Promise.resolve(answer(200, { ...TRADE_LEAGUE, ...extra }));
      render(
        <TradeAnalyzer
          serverUrl={SERVER}
          fetch={fetchFn}
          token={TOKEN}
          platform="espn"
          leagueId="123"
          username={null}
        />,
      );
      await screen.findByText("Trade analyzer");
      expect(screen.getByRole("status").textContent).toMatch(text);
      fireEvent.click(screen.getByLabelText(/Star Back/));
      const button = screen.getByRole("button", { name: "Analyze trade" });
      expect((button as HTMLButtonElement).disabled).toBe(false);
    } finally {
      vi.useRealTimers();
    }
  });

  it.each([
    ["America/Los_Angeles", "Trades close Wednesday, December 2."],
    ["Pacific/Auckland", "Trades close Thursday, December 3."],
  ])("names the closing day in the reader's own time zone (%s)", (zone, expected) => {
    vi.stubEnv("TZ", zone);
    try {
      const league = { ...TRADE_LEAGUE, deadlineAt: "2026-12-02T17:00:00Z" };
      expect(deadlineNotice(league, Date.parse("2026-11-28T12:00:00Z"))).toBe(expected);
    } finally {
      vi.unstubAllEnvs();
    }
  });

  it("says nothing without a deadline, or with one over a week away", () => {
    const now = Date.parse("2026-11-20T00:00:00Z");
    for (const extra of [
      {}, // an older server or extension
      { deadlineAt: null, deadlineWeek: null },
      { deadlineAt: "not a date" },
      { deadlineAt: "2026-12-02T17:00:00Z" },
      { deadlineWeek: 10 }, // the league is in week 9
    ]) {
      expect(deadlineNotice({ ...TRADE_LEAGUE, ...extra }, now)).toBeNull();
    }
  });

  it("asks for the key, and can try again after a failure", async () => {
    let calls = 0;
    const fetchFn: LeagueFetch = () => {
      calls += 1;
      return Promise.resolve(answer(calls === 1 ? 500 : 401));
    };
    render(
      <TradeAnalyzer
        serverUrl={SERVER}
        fetch={fetchFn}
        token={TOKEN}
        platform="espn"
        leagueId="123"
        username={null}
      />,
    );
    await screen.findByText(/answered 500/);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByText(/access key/);
  });
});

const IDEAS: TradeIdeasOut = {
  week: 9,
  weeksCounted: 6,
  hidden: false,
  unavailable: null,
  projectionsAt: null,
  ideas: [
    {
      teamId: "2",
      label: "Rams",
      gives: [p("w1", "Wide One", "WR", 80)],
      gets: [p("r2", "Other Back", "RB", 90)],
      drops: [],
      yourWeekly: 2.5,
      theirWeekly: -1.2,
    },
  ],
};

describe("trades worth offering", () => {
  function server(ideas: unknown, status = 200): { fetch: LeagueFetch; urls: string[] } {
    const urls: string[] = [];
    const fetch: LeagueFetch = (url, init) => {
      urls.push(`${init.method ?? "GET"} ${url} ${init.body ?? ""}`);
      if (url.endsWith("/trade-ideas")) return Promise.resolve(answer(status, ideas));
      return Promise.resolve(answer(200, TRADE_LEAGUE));
    };
    return { fetch, urls };
  }

  function show(fetch: LeagueFetch, platform: "sleeper" | "espn" = "sleeper") {
    render(
      <TradeAnalyzer
        serverUrl={SERVER}
        fetch={fetch}
        token={TOKEN}
        platform={platform}
        leagueId={LEAGUE}
        username="me_user"
      />,
    );
  }

  it("asks for the person's team and opens an idea in the analyzer", async () => {
    const { fetch, urls } = server(IDEAS);
    show(fetch);
    await screen.findByText(/can't tell whether yours will be accepted/);
    expect(urls).toContain(
      `POST ${SERVER}/api/v1/sleeper/leagues/${LEAGUE}/trade-ideas {"team":"1"}`,
    );
    expect(screen.getByText(/\+2\.5 points a week for you, -1\.2 for/)).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/helps both|win-win/i);
    const analyze = screen.getByRole<HTMLButtonElement>("button", { name: "Analyze trade" });
    expect(analyze.disabled).toBe(true);
    fireEvent.click(
      screen.getByRole("button", { name: "Open in the analyzer: Wide One for Other Back" }),
    );
    await waitFor(() => expect(analyze.disabled).toBe(false));
    const checked = screen
      .getAllByRole<HTMLInputElement>("checkbox")
      .filter((box) => box.checked)
      .map((box) => box.closest("label")?.textContent);
    expect(checked).toHaveLength(2);
    expect(checked.join()).toMatch(/Wide One.*Other Back/);
  });

  it("names who would have to be dropped, only when someone would", async () => {
    const [idea] = IDEAS.ideas;
    const drops = [p("w1", "Spare Guy", "WR", 5)];
    show(server({ ...IDEAS, ideas: [{ ...idea!, drops }] }).fetch);
    await screen.findByText("You'd have to drop Spare Guy to fit your roster.");
    cleanup();
    show(server(IDEAS).fetch);
    await screen.findByText(/can't tell whether yours will be accepted/);
    expect(document.body.textContent).not.toContain("have to drop");
  });

  it("says when nothing is worth offering, or why there can be no ideas", async () => {
    show(server({ ...IDEAS, ideas: [] }).fetch);
    await screen.findByText("No trade looks worth offering this week.");
    cleanup();
    show(server({ ...IDEAS, ideas: [], unavailable: "Trade ideas start in week 4." }).fetch);
    await screen.findByText("Trade ideas start in week 4.");
  });

  it("shows nothing for a hidden league", async () => {
    const hidden = server({ ...IDEAS, hidden: true, ideas: [] });
    show(hidden.fetch);
    await waitFor(() => expect(screen.queryByText("Trades worth offering")).toBeNull());
    await screen.findByRole("button", { name: "Analyze trade" });
  });

  it("asks the ESPN route on ESPN leagues and says how that was tested", async () => {
    const espn = server(IDEAS);
    show(espn.fetch, "espn");
    await screen.findByText(/only tested on made-up leagues/);
    expect(espn.urls.join()).toContain(`/api/v1/espn/leagues/${LEAGUE}/trade-ideas {"team":"1"}`);
    expect(screen.getByText(/analyzer values players its own way/)).toBeTruthy();
    expect(screen.getByText(/Ideas are for redraft leagues/)).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/helps both|win-win/i);
    cleanup();
    show(server(IDEAS).fetch);
    await screen.findByText(/can't tell whether yours will be accepted/);
    expect(document.body.textContent).not.toContain("made-up leagues");
  });

  it("shows the server's reason when an ESPN league lacks scoring rules", async () => {
    const why = "Open your league on ESPN with the newest extension first.";
    show(server({ ...IDEAS, ideas: [], unavailable: why }).fetch, "espn");
    await screen.findByText(why);
  });

  it("offers another try when the server takes too long", async () => {
    const { fetch, urls } = server({}, 503);
    show(fetch);
    await screen.findByText("The server couldn't look for trades just now.");
    fireEvent.click(screen.getByRole("button", { name: "Look again" }));
    await waitFor(() => expect(urls.filter((u) => u.includes("trade-ideas"))).toHaveLength(2));
  });

  it("gives up on a server that never answers, and refuses an odd answer", async () => {
    const never: LeagueFetch = (_url, init) =>
      new Promise((_resolve, reject) => {
        init.signal?.addEventListener("abort", () => reject(new Error("aborted")));
      });
    const slow = await loadTradeIdeas(never, SERVER, TOKEN, "sleeper", LEAGUE, "1", 5);
    expect(slow).toMatchObject({ kind: "problem" });
    const odd = await loadTradeIdeas(
      () => Promise.resolve(answer(200, { ideas: [{}] })),
      SERVER,
      TOKEN,
      "sleeper",
      LEAGUE,
      "1",
    );
    expect(odd).toMatchObject({ kind: "problem" });
  });
});
