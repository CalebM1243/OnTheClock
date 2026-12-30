import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type {
  OfferOut,
  OffersOut,
  TradeAnalysisOut,
  TradeIdeasOut,
  TradeLeagueOut,
  TradeSideOut,
} from "../src/core/api.gen";
import { CARRY_KEY } from "../src/core/trade-carry";
import { differsFrom } from "../src/league/TradeAnswer";
import { sendSteps } from "../src/league/TradeSend";
import { TradeAnalyzer, deadlineNotice, teamName } from "../src/league/TradeAnalyzer";
import { confidenceLine, verdictWords } from "../src/league/trade-words";
import type { LeagueFetch } from "../src/league/load";
import { whyNoIdeas } from "../src/league/TradeIdeas";
import { offerSentence } from "../src/league/TradeSend";
import {
  analyzeTrade,
  loadTradeIdeas,
  loadTradeLeague,
  looksLikeAnalysis,
  looksLikeTradeLeague,
  signed,
} from "../src/league/trade-load";

afterEach(cleanup);

const RUSH = "Managers make almost twice as many trades this week as the week before.";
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
  keepsPlayers: false,
  teams: [
    {
      teamId: "1",
      label: "Little Lambs",
      mine: true,
      record: "6-2",
      tendency: null,
      reserve: [],
      players: [p("r1", "Star Back", "RB", 120), p("w1", "Wide One", "WR", 80)],
    },
    {
      teamId: "2",
      label: "Rams",
      mine: false,
      record: "3-5",
      tendency: null,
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
    value: -30,
    starts: [],
    weekly: [],
    ...over,
  };
}

const ANALYSIS: TradeAnalysisOut = {
  week: 9,
  weeksCounted: 6,
  projectionsAt: null,
  byesKnown: true,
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
      value: 30,
    }),
  ],
};

/** Waits for the two sides, then opens both rosters ("Add a player"). */
async function sidesReady() {
  await screen.findByRole("heading", { name: /^(You give|Team giving)$/ });
  openRosters();
}

function openRosters() {
  for (const button of screen.queryAllByRole("button", { name: /^Add a player/ }))
    fireEvent.click(button);
}

/** Ticks the named players in the open rosters, then closes both ("Done"). */
function choose(...players: string[]) {
  for (const name of players) fireEvent.click(screen.getByLabelText(new RegExp(name)));
  for (const done of screen.getAllByRole("button", { name: "Done" })) fireEvent.click(done);
}

/** Opens the trade ideas, once the server has said there are some. */
async function findView() {
  fireEvent.click(await screen.findByRole("button", { name: "Find a trade" }));
}

function answer(status: number, body: unknown = {}) {
  return { status, json: () => Promise.resolve(body) };
}

describe("trade analyzer data", () => {
  it("says first what is missing in the numbers", async () => {
    const note = "Injury news isn't available right now. Check the players before you trade.";
    const fetch = vi.fn<LeagueFetch>(() =>
      Promise.resolve({
        status: 200,
        json: () => Promise.resolve({ ...TRADE_LEAGUE, notes: [note] }),
      }),
    );
    render(
      <TradeAnalyzer
        serverUrl={SERVER}
        fetch={fetch}
        token={TOKEN}
        platform="espn"
        leagueId="123"
        username=""
      />,
    );
    expect(await screen.findByText(note)).toBeTruthy();
  });

  it("formats points and team names", () => {
    expect(signed(3)).toBe("+3.0");
    expect(signed(-2.25)).toBe("−2.3");
    expect(signed(-0.04)).toBe("0.0");
    expect(signed(0.04)).toBe("0.0");
    expect(signed(0)).toBe("0.0");
    expect(teamName(TRADE_LEAGUE.teams[0]!)).toBe("Little Lambs (you) · 6-2");
    expect(confidenceLine(ANALYSIS)).toBe(
      "Rams is ahead by 75 points on this number, next 6 weeks. In real trades this lopsided, with about as many weeks left and players moving, the side ahead came out ahead 79% of the time.",
    );
    const top = { favoured: "1", gap: 140, rate: 0.55 };
    expect(confidenceLine({ ...ANALYSIS, weeksCounted: 1, confidence: top })).toContain(
      "Little Lambs is ahead by 140 points on this number, this week. In real trades this lopsided",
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
    expect(espn).toEqual([`${SERVER}/api/v1/espn/leagues/123/trade-league?rosters=true`]);
    const cases: [number, string][] = [
      [401, "needs-key"],
      [404, "wasn't found"],
      [409, "isn't ready yet"],
      [429, "Wait a minute"],
      [500, "500"],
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
    expect(thrown).toMatchObject({ kind: "problem", message: expect.stringContaining("connect") });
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
  it("does not show the answer to the old trade under the new picks", async () => {
    const waiting: (() => void)[] = [];
    const fetchFn: LeagueFetch = (url) =>
      url.endsWith("/trade-analysis")
        ? new Promise((done) => {
            waiting.push(() => done(answer(200, ANALYSIS)));
          })
        : Promise.resolve(answer(200, TRADE_LEAGUE));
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
    await sidesReady();
    fireEvent.click(screen.getByLabelText(/Star Back/));
    fireEvent.click(screen.getByLabelText(/Other Back/));
    await waitFor(() => expect(waiting).toHaveLength(1));
    fireEvent.click(screen.getByLabelText(/Wide One/));
    waiting[0]?.();
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByText("What this trade changes")).toBeNull();
    // Asked again by itself, and that answer shows.
    await waitFor(() => expect(waiting).toHaveLength(2));
    waiting[1]?.();
    expect(await screen.findByText("What this trade changes")).toBeTruthy();
  });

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
    await sidesReady();
    // What PlayerPoints.window() counts: the playoffs only once the regular season is over.
    expect(screen.getByText(/in the playoffs\s+once they start/)).toBeTruthy();
    expect(document.querySelector("[data-analyze]")).toBeNull();
    fireEvent.click(screen.getByLabelText(/Star Back/));
    const scrolled = vi.fn();
    Element.prototype.scrollIntoView = scrolled;
    fireEvent.click(screen.getByLabelText(/Other Back/));
    expect(screen.getAllByText(/IR/).length).toBeGreaterThan(0);
    await screen.findByText("What this trade changes");
    // It came while picking: the page hasn't moved.
    expect(scrolled).not.toHaveBeenCalled();
    expect(JSON.parse(posted[0] ?? "{}")).toEqual({
      teamA: "1",
      teamB: "2",
      aGives: ["r1"],
      bGives: ["r2"],
    });
    // the number is the lineup change alone: no split into parts
    expect(screen.getByText("Worse for you")).toBeTruthy();
    // points a week large, the whole stretch small under it; your own stand in the answer only
    expect(document.querySelector("[data-analyze]")?.textContent).toContain("−5.0 a week");
    expect(screen.getAllByText("−5.0")).toHaveLength(1);
    expect(screen.getAllByText("−30.0, next 6 weeks")).toHaveLength(1);
    expect(screen.queryByText(/players' points/)).toBeNull();
    expect(screen.getByText("Has to drop Hurt Guy to fit the roster.")).toBeTruthy();
    expect(screen.getByText(/a player who\s+would not start for a team adds nothing/)).toBeTruthy();
    expect(screen.queryByText(/quarter|71%|63%/)).toBeNull();
    expect(screen.getByText(/came out ahead 79% of the time/)).toBeTruthy();
    expect(screen.queryByText(/Playoffs|Title/)).toBeNull();
    expect(screen.getByText(/Estimate, not a promise/)).toBeTruthy();
    expect(screen.getByText(/8,116 real Sleeper trades from 2022 to 2025/)).toBeTruthy();
    expect(screen.getByText(/this number named the side that gained more 60% of the/)).toBeTruthy();
    expect(screen.getByText(/not advice on whether to accept/)).toBeTruthy();
    expect(screen.queryByText(/gains \d+ more/)).toBeNull();
    // Changing a pick dims the old answer, out of reach, until the new one is here.
    fireEvent.click(screen.getByLabelText(/Wide One/));
    await screen.findByText("Checking…", { selector: ".otl-checking" });
    expect(document.querySelector(".otl-answer-box > [inert]")).not.toBeNull();
    await waitFor(() => expect(posted).toHaveLength(2));
    await waitFor(() => expect(screen.queryByText("Checking…")).toBeNull());
  });

  it("drops an answer that lands after the picks changed", async () => {
    let land: () => void = () => undefined;
    const fetchFn: LeagueFetch = (url) =>
      url.endsWith("/trade-analysis")
        ? new Promise((resolve) => {
            land = () => resolve(answer(200, ANALYSIS));
          })
        : Promise.resolve(answer(200, TRADE_LEAGUE));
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
    await sidesReady();
    fireEvent.click(screen.getByLabelText(/Star Back/));
    fireEvent.click(screen.getByLabelText(/Other Back/));
    await act(() => new Promise((done) => setTimeout(done, 750)));
    fireEvent.click(screen.getByLabelText(/Wide One/));
    await act(async () => {
      land();
      await new Promise((done) => setTimeout(done, 0));
    });
    expect(screen.queryByText("What this trade changes")).toBeNull();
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
      await sidesReady();
      // The ideas panel's own waiting line is a status too: look at the deadline note.
      const notes = screen.getAllByRole("status").map((el) => el.textContent ?? "");
      expect(notes.some((note) => text.test(note))).toBe(true);
      fireEvent.click(screen.getByLabelText(/Star Back/));
      fireEvent.click(screen.getByLabelText(/Other Back/));
      expect(document.querySelector("[data-analyze]")).not.toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it.each([
    ["America/Los_Angeles", "Trades close Wednesday, December 2. " + RUSH],
    ["Pacific/Auckland", "Trades close Thursday, December 3. " + RUSH],
  ])("names the closing day in the reader's own time zone (%s)", (zone, expected) => {
    vi.stubEnv("TZ", zone);
    try {
      const league = { ...TRADE_LEAGUE, deadlineAt: "2026-12-02T17:00:00Z" };
      expect(deadlineNotice(league, Date.parse("2026-11-28T12:00:00Z"))).toBe(expected);
    } finally {
      vi.unstubAllEnvs();
    }
  });

  it("says the deadline week is busy only in the deadline week", () => {
    const sleeper = { ...TRADE_LEAGUE, deadlineWeek: 9 }; // the league is in week 9
    expect(deadlineNotice(sleeper, 0)).toBe("Trades close after the last game of week 9. " + RUSH);
    expect(deadlineNotice({ ...sleeper, deadlineWeek: 10 }, 0)).toBeNull(); // the week before
    expect(deadlineNotice({ ...sleeper, deadlineWeek: 8 }, 0)).toBe(
      "Your league's trade deadline has passed.",
    ); // after it
    const espn = { ...TRADE_LEAGUE, deadlineAt: "2026-12-02T17:00:00Z" };
    expect(deadlineNotice(espn, Date.parse("2026-12-01T12:00:00Z"))).toContain(RUSH);
    expect(deadlineNotice(espn, Date.parse("2026-11-20T12:00:00Z"))).toBeNull(); // 12 days away
    expect(deadlineNotice(espn, Date.parse("2026-12-03T12:00:00Z"))).toBe(
      "Your league's trade deadline has passed.",
    );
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
    await screen.findByText(/500/);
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
  offers: { available: false, offers: [] },
  ideas: [
    {
      teamId: "2",
      label: "Rams",
      gives: [p("w1", "Wide One", "WR", 80)],
      gets: [p("r2", "Other Back", "RB", 90)],
      drops: [],
      yourWeekly: 2.5,
      theirWeekly: -1.2,
      tendency: null,
    },
  ],
};

describe("trades worth offering", () => {
  function server(ideas: unknown, status = 200): { fetch: LeagueFetch; urls: string[] } {
    const urls: string[] = [];
    const fetch: LeagueFetch = (url, init) => {
      urls.push(`${init.method ?? "GET"} ${url} ${init.body ?? ""}`);
      if (url.endsWith("/trade-ideas"))
        return Promise.resolve(answer(status, status === 200 ? ideas : { detail: "x" }));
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
    await findView();
    await screen.findByText(/can't tell whether yours will be accepted/);
    expect(urls).toContain(
      `POST ${SERVER}/api/v1/sleeper/leagues/${LEAGUE}/trade-ideas {"team":"1"}`,
    );
    expect(screen.getByText("+2.5").parentElement?.textContent).toBe("+2.5 a week for you");
    expect(screen.getByText("For them: −1.2 points a week.")).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/helps both|win-win/i);
    fireEvent.click(
      screen.getByRole("button", { name: "Check this trade: Wide One for Other Back" }),
    );
    await screen.findByRole("button", { name: "Remove Wide One" });
    openRosters();
    const checked = screen
      .getAllByRole<HTMLInputElement>("checkbox")
      .filter((box) => box.checked)
      .map((box) => box.closest("label")?.textContent);
    expect(checked).toHaveLength(2);
    expect(checked.join()).toMatch(/Wide One.*Other Back/);
  });

  it("names the two team pickers apart", async () => {
    show(server(IDEAS).fetch);
    expect(await screen.findByRole("combobox", { name: "You give: team" })).toBeTruthy();
    expect(screen.getByRole("combobox", { name: "You get: team" })).toBeTruthy();
  });

  it("names who would have to be dropped, only when someone would", async () => {
    const [idea] = IDEAS.ideas;
    const drops = [p("w1", "Spare Guy", "WR", 5)];
    show(server({ ...IDEAS, ideas: [{ ...idea!, drops }] }).fetch);
    await findView();
    await screen.findByText(/You'd have to drop Spare Guy to fit your roster\./);
    cleanup();
    show(server(IDEAS).fetch);
    await findView();
    await screen.findByText(/can't tell whether yours will be accepted/);
    expect(document.body.textContent).not.toContain("have to drop");
  });

  it("says when nothing is worth offering, or why there can be no ideas", async () => {
    show(server({ ...IDEAS, ideas: [] }).fetch);
    await findView();
    await screen.findByText("No trade looks worth offering this week.");
    cleanup();
    show(server({ ...IDEAS, ideas: [], unavailable: "Trade ideas start in week 4." }).fetch);
    await findView();
    await screen.findByText("Trade ideas start in week 4.");
  });

  it("says what a bare reason is the reason for", async () => {
    show(
      server({
        ...IDEAS,
        hidden: true,
        ideas: [],
        unavailable: "The regular season is nearly over.",
      }).fetch,
    );
    await findView();
    await screen.findByText("No trade ideas right now. The regular season is nearly over.");
    expect(whyNoIdeas("Trade ideas are only for redraft leagues.")).toBe(
      "Trade ideas are only for redraft leagues.",
    );
  });

  it("shows nothing for a hidden league", async () => {
    const hidden = server({ ...IDEAS, hidden: true, ideas: [] });
    show(hidden.fetch);
    await findView();
    await waitFor(() => expect(screen.queryByText("Trades worth offering")).toBeNull());
    expect(screen.getByRole("heading", { name: "You give" })).toBeTruthy();
  });

  it("asks the ESPN route on ESPN leagues and says how that was tested", async () => {
    const espn = server(IDEAS);
    show(espn.fetch, "espn");
    await findView();
    await screen.findByText(/only tested on made-up leagues/);
    expect(espn.urls.join()).toContain(`/api/v1/espn/leagues/${LEAGUE}/trade-ideas {"team":"1"}`);
    expect(screen.getByText(/analyzer values players its own way/)).toBeTruthy();
    expect(screen.getByText(/Ideas are for redraft leagues/)).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/helps both|win-win/i);
    cleanup();
    show(server(IDEAS).fetch);
    await findView();
    await screen.findByText(/can't tell whether yours will be accepted/);
    expect(document.body.textContent).not.toContain("made-up leagues");
  });

  it("shows the server's reason when an ESPN league lacks scoring rules", async () => {
    const why = "Open your league on ESPN with the newest extension first.";
    show(server({ ...IDEAS, ideas: [], unavailable: why }).fetch, "espn");
    await findView();
    await screen.findByText(why);
  });

  it("offers another try when the server takes too long", async () => {
    const { fetch, urls } = server({}, 503);
    show(fetch);
    await findView();
    await screen.findByText("We couldn't look for trades just now.");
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

describe("who tends to trade", () => {
  const LABELLED: TradeLeagueOut = {
    ...TRADE_LEAGUE,
    teams: [
      { ...TRADE_LEAGUE.teams[0]!, tendency: "Less likely to trade" },
      { ...TRADE_LEAGUE.teams[1]!, tendency: "More likely to trade" },
    ],
  };

  function show(league: TradeLeagueOut, ideas: TradeIdeasOut) {
    const fetchFn: LeagueFetch = (url) =>
      Promise.resolve(answer(200, url.endsWith("/trade-ideas") ? ideas : league));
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
  }

  it("shows the label beside the team picked and beside the team in an idea", async () => {
    show(LABELLED, {
      ...IDEAS,
      ideas: [{ ...IDEAS.ideas[0]!, tendency: "More likely to trade" }],
    });
    await findView();
    await screen.findByText(/can't tell whether yours will be accepted/);
    // beside the Rams in the picker and in the idea; my own team has none
    expect(screen.getAllByText("More likely to trade")).toHaveLength(2);
    expect(screen.queryByText("Less likely to trade")).toBeNull();
    expect(screen.getByText(/It says who to ask, not who will say yes/)).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/chance (of|that).*accept|likely to accept/i);
  });

  it("shows no label and no explanation without labels", async () => {
    show(TRADE_LEAGUE, IDEAS);
    await findView();
    await screen.findByText(/can't tell whether yours will be accepted/);
    expect(screen.queryByText(/Less likely to trade|More likely to trade/)).toBeNull();
    expect(screen.queryByText(/who to ask/)).toBeNull();
  });

  it.each([
    ["the deadline has passed", { deadlineWeek: 8 }],
    ["trades are switched off", { tradesOff: true }],
  ])("shows no label once %s, and the check stays (#3006)", async (_, extra) => {
    show({ ...LABELLED, ...extra }, IDEAS);
    await screen.findAllByRole("combobox");
    expect(screen.queryByText(/Less likely to trade|More likely to trade/)).toBeNull();
  });

  it("says how fast offers are accepted, under the ideas", async () => {
    show(TRADE_LEAGUE, IDEAS);
    await findView();
    await screen.findByText(
      /Most accepted offers are accepted fast: about 7 in 10 within a day and 19 in 20 within three. After three days, try another offer./,
    );
  });

  it("changes neither the ideas nor their order", async () => {
    const two: TradeIdeasOut = {
      ...IDEAS,
      ideas: [
        { ...IDEAS.ideas[0]!, label: "Rams", tendency: "Less likely to trade" },
        { ...IDEAS.ideas[0]!, teamId: "3", label: "Cats", gets: [p("c1", "Cat Back", "RB", 70)] },
      ],
    };
    show(LABELLED, two);
    await findView();
    await screen.findByText("Cats", { exact: false });
    const order = screen
      .getAllByRole("button", { name: /^Check this trade/ })
      .map((b) => b.getAttribute("aria-label"));
    expect(order).toEqual([
      "Check this trade: Wide One for Other Back",
      "Check this trade: Wide One for Cat Back",
    ]);
  });
});

describe("a league that keeps its players", () => {
  const line = "This league keeps its players. This counts this season only.";
  const show = (league: TradeLeagueOut, dynasty = false): void =>
    void render(
      <TradeAnalyzer
        serverUrl={SERVER}
        fetch={() => Promise.resolve(answer(200, league))}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        username="me_user"
        dynasty={dynasty}
      />,
    );

  it("has the way to dynasty values, if it is a dynasty league", async () => {
    show({ ...TRADE_LEAGUE, keepsPlayers: true }, true);
    const link = await screen.findByRole("link", { name: "Check it with dynasty values" });
    expect(link.getAttribute("href")).toBe("/app/dynasty/#trade");
  });

  it("is told that a trade counts this season only (issue #1567)", async () => {
    show({ ...TRADE_LEAGUE, keepsPlayers: true });
    await screen.findByText(line);
    expect(screen.queryByRole("link", { name: /dynasty values/ })).toBeNull();
  });

  it("alone: a one-season league is told nothing", async () => {
    show(TRADE_LEAGUE);
    await screen.findByRole("button", { name: "Find a trade" });
    expect(screen.queryByText(line)).toBeNull();
  });
});

describe("who starts more or less", () => {
  const WITH_DETAIL: TradeAnalysisOut = {
    ...ANALYSIS,
    sides: [
      side({
        starts: [
          { player: p("r2", "Other Back", "RB", 90), before: 0, after: 5 / 6 },
          { player: p("r1", "Star Back", "RB", 120), before: 1, after: 0 },
          { player: p("w1", "Wide One", "WR", 80), before: 2 / 6, after: 3 / 6 },
        ],
        weekly: [
          { week: 9, change: -10, bye: [] },
          { week: 10, change: 4.5, bye: ["Other Back"] },
          { week: 11, change: 0, bye: [] },
        ],
      }),
      ANALYSIS.sides[1]!,
    ],
  };

  async function shown(analysis: TradeAnalysisOut) {
    const fetchFn: LeagueFetch = (url) =>
      Promise.resolve(answer(200, url.endsWith("/trade-analysis") ? analysis : TRADE_LEAGUE));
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
    await sidesReady();
    fireEvent.click(screen.getByLabelText(/Star Back/));
    fireEvent.click(screen.getByLabelText(/Other Back/));
    await screen.findByText("What this trade changes");
  }

  it("lists who starts more and who starts less, out of the weeks counted", async () => {
    await shown(WITH_DETAIL);
    expect(screen.getByRole("heading", { name: "Starts more" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Starts less" })).toBeTruthy();
    expect(screen.getByText(/5 of 6 weeks, was 0/).closest("li")?.textContent).toMatch(
      /^Other Back 5 of 6 weeks, was 0/,
    );
    expect(screen.getByText(/3 of 6 weeks, was 2/).closest("li")?.textContent).toMatch(/Wide One/);
    const less = screen.getByText(/0 of 6 weeks, was 6/).closest("li");
    expect(less?.textContent).toMatch(/^Star Back/);
    // the second side has none to list
    expect(screen.getAllByRole("heading", { name: "Starts more" })).toHaveLength(1);
  });

  it("shows the change each week with its number, and marks a bye", async () => {
    await shown(WITH_DETAIL);
    const rows = screen
      .getAllByRole("listitem")
      .filter((li) => /^Week \d+/.test(li.textContent ?? ""));
    expect(rows.map((li) => li.textContent)).toEqual([
      "Week 9−10.0",
      "Week 10+4.5 bye: Other Back",
      "Week 110.0",
    ]);
  });

  it("adds nothing when no one's starts change and no weeks are given", async () => {
    await shown(ANALYSIS);
    expect(screen.queryByRole("heading", { name: /Starts (more|less)/ })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Change each week" })).toBeNull();
  });

  it("says byes are in the numbers, or that they are missing", async () => {
    await shown(ANALYSIS);
    expect(screen.getByText(/Byes are in the numbers \(from the season's schedule\)/)).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/Byes after next week/);
    cleanup();
    sessionStorage.clear();
    await shown({ ...ANALYSIS, byesKnown: false });
    expect(
      screen.getByText(/Byes are missing from the numbers: the season's schedule couldn't be read/),
    ).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/Byes are in the numbers/);
  });
});

describe("offers for one player", () => {
  const NAMED: TradeIdeasOut = {
    ...IDEAS,
    ideas: [
      {
        ...IDEAS.ideas[0]!,
        gives: [p("w1", "Wide One", "WR", 80)],
        gets: [p("r2", "Other Back", "RB", 90)],
      },
      {
        ...IDEAS.ideas[0]!,
        gives: [p("r1", "Star Back", "RB", 120)],
        gets: [p("r2", "Other Back", "RB", 90), p("w2", "Hurt Guy", "WR", 0)],
        yourWeekly: 0.8,
      },
    ],
  };

  function served(ideas: (body: string) => unknown): { fetch: LeagueFetch; bodies: string[] } {
    const bodies: string[] = [];
    const fetch: LeagueFetch = (url, init) => {
      if (url.endsWith("/trade-ideas")) {
        const body = String(init.body);
        bodies.push(body);
        return Promise.resolve(answer(200, ideas(body)));
      }
      return Promise.resolve(answer(200, TRADE_LEAGUE));
    };
    return { fetch, bodies };
  }

  function show(fetch: LeagueFetch) {
    render(
      <TradeAnalyzer
        serverUrl={SERVER}
        fetch={fetch}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        username="me_user"
      />,
    );
  }

  const usual = (body: string): unknown => (body.includes('"get"') ? NAMED : IDEAS);

  it("has a button for each skill player, named after him, once ideas are shown", async () => {
    const { fetch } = served(usual);
    show(fetch);
    await sidesReady();
    expect(screen.queryByRole("button", { name: /for him/ })).toBeNull(); // only once chosen
    choose("Star Back", "Wide One", "Other Back", "Hurt Guy");
    await screen.findByRole("button", { name: "Find offers for him: Other Back" });
    expect(screen.getByRole("button", { name: "Find a trade for him: Star Back" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Find a trade for him: Wide One" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Find offers for him: Hurt Guy" })).toBeTruthy();
  });

  it("has no buttons when no ideas are shown, and none for a kicker or defense", async () => {
    show(served(() => ({ ...IDEAS, hidden: true, ideas: [] })).fetch);
    await findView();
    await waitFor(() => expect(screen.queryByRole("button", { name: "Find a trade" })).toBeNull());
    await sidesReady();
    choose("Star Back", "Other Back");
    expect(screen.queryByRole("button", { name: /Find (offers|a trade) for him/ })).toBeNull();
    cleanup();
    const league = {
      ...TRADE_LEAGUE,
      teams: [
        { ...TRADE_LEAGUE.teams[0]!, players: [p("k1", "Kicker One", "K", 50)] },
        { ...TRADE_LEAGUE.teams[1]!, players: [p("d2", "Their Defense", "DEF", 60)] },
      ],
    };
    const fetch: LeagueFetch = (url) =>
      Promise.resolve(answer(200, url.endsWith("/trade-ideas") ? IDEAS : league));
    show(fetch);
    await sidesReady();
    choose("Kicker One", "Defense");
    await findView();
    await screen.findByText(/can't tell whether yours will be accepted/);
    expect(screen.queryByRole("button", { name: /Find (offers|a trade) for him/ })).toBeNull();
  });

  it("asks for one player to get, shows every offer for him, and goes back", async () => {
    const { fetch, bodies } = served(usual);
    show(fetch);
    await sidesReady();
    choose("Other Back");
    fireEvent.click(await screen.findByRole("button", { name: "Find offers for him: Other Back" }));
    await screen.findByRole("heading", { name: "Offers for Other Back" });
    await screen.findByText(/Offers for a player you name gained about half a point/);
    expect(bodies.at(-1)).toBe('{"team":"1","get":"r2"}');
    expect(screen.getAllByRole("button", { name: /^Check this trade/ })).toHaveLength(2);
    expect(document.body.textContent).not.toMatch(/helps both|win-win/i);
    fireEvent.click(screen.getByRole("button", { name: "Back to the usual ideas" }));
    await screen.findByRole("heading", { name: "Trades worth offering" });
    expect(bodies.at(-1)).toBe('{"team":"1"}');
  });

  it("asks for one player to give", async () => {
    const { fetch, bodies } = served(usual);
    show(fetch);
    await sidesReady();
    choose("Wide One");
    fireEvent.click(await screen.findByRole("button", { name: "Find a trade for him: Wide One" }));
    await screen.findByRole("heading", { name: "Offers for Wide One" });
    expect(bodies.at(-1)).toBe('{"team":"1","give":"w1"}');
  });

  it("opens one of the offers in the analyzer", async () => {
    show(served(usual).fetch);
    await sidesReady();
    choose("Other Back");
    fireEvent.click(await screen.findByRole("button", { name: "Find offers for him: Other Back" }));
    fireEvent.click(
      await screen.findByRole("button", {
        name: "Check this trade: Star Back for Other Back and Hurt Guy",
      }),
    );
    openRosters();
    const checked = screen
      .getAllByRole<HTMLInputElement>("checkbox")
      .filter((box) => box.checked)
      .map((box) => box.closest("label")?.textContent);
    expect(checked).toHaveLength(3);
  });

  it("says so when no offer for him passes the checks", async () => {
    show(served((b) => (b.includes('"get"') ? { ...IDEAS, ideas: [] } : IDEAS)).fetch);
    await sidesReady();
    choose("Other Back");
    fireEvent.click(await screen.findByRole("button", { name: "Find offers for him: Other Back" }));
    await screen.findByText(
      "No offer for Other Back passes our checks: each one hurts you, costs them more than 2 points a week, or doesn't look like trades people make.",
    );
    expect(screen.getByRole("button", { name: "Back to the usual ideas" })).toBeTruthy();
  });

  it("shows the server's reason, and a way back, when his offers can't be worked out", async () => {
    show(
      served((b) =>
        b.includes('"get"')
          ? { ...IDEAS, ideas: [], unavailable: "He couldn't be matched." }
          : IDEAS,
      ).fetch,
    );
    await sidesReady();
    choose("Other Back");
    fireEvent.click(await screen.findByRole("button", { name: "Find offers for him: Other Back" }));
    await screen.findByText("He couldn't be matched.");
    fireEvent.click(screen.getByRole("button", { name: "Back to the usual ideas" }));
    await screen.findByText(/can't tell whether yours will be accepted/);
  });

  it("marks the player being looked at", async () => {
    show(served(usual).fetch);
    await sidesReady();
    choose("Other Back");
    const button = await screen.findByRole("button", { name: "Find offers for him: Other Back" });
    expect(button.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(button);
    await screen.findByRole("heading", { name: "Offers for Other Back" });
    fireEvent.click(screen.getByRole("button", { name: "Check a trade" }));
    expect(
      screen
        .getByRole("button", { name: "Find offers for him: Other Back" })
        .getAttribute("aria-pressed"),
    ).toBe("true");
  });
});

describe("remembering offers", () => {
  const BASE = `${SERVER}/api/v1/sleeper/leagues/${LEAGUE}`;
  const idea = IDEAS.ideas[0]!;

  function marked(status: OfferOut["status"], id = "a".repeat(64)): OfferOut {
    return {
      id,
      teamId: "2",
      label: "Rams",
      gives: [p("w1", "Wide One", "WR", 80)],
      gets: [p("r2", "Other Back", "RB", 90)],
      week: 9,
      yourWeekly: 2.5,
      theirWeekly: -1.2,
      status,
      at: "2026-12-20T12:00:00Z",
    };
  }

  /** A server that keeps marks: the ideas it returns leave out a marked idea. */
  function keeping(available: boolean, putStatus = 200, hidden = false, open = false) {
    const calls: string[] = [];
    let offers: OfferOut[] = open ? [marked("offered")] : [];
    const fetch: LeagueFetch = (url, init) => {
      calls.push(`${init.method ?? "GET"} ${url.replace(BASE, "")} ${init.body ?? ""}`.trim());
      if (init.method === "PUT") {
        const body = JSON.parse(init.body ?? "{}") as { status: OfferOut["status"] };
        if (putStatus === 200) offers = [marked(body.status)];
        return Promise.resolve(answer(putStatus, body));
      }
      if (init.method === "DELETE") {
        offers = [];
        return Promise.resolve(answer(204));
      }
      if (url.endsWith("/trade-ideas")) {
        const out: OffersOut = { available, offers };
        const ideas = offers.length === 0 ? IDEAS.ideas : [];
        return Promise.resolve(answer(200, { ...IDEAS, ideas, hidden, offers: out }));
      }
      if (url.endsWith("/trade-analysis")) return Promise.resolve(answer(200, ANALYSIS));
      return Promise.resolve(answer(200, TRADE_LEAGUE));
    };
    return { fetch, calls };
  }

  function show(fetch: LeagueFetch) {
    render(
      <TradeAnalyzer
        serverUrl={SERVER}
        fetch={fetch}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        username="me_user"
      />,
    );
  }

  it("shows no buttons without an account that keeps offers", async () => {
    show(keeping(false).fetch);
    await findView();
    await screen.findByText(/can't tell whether yours will be accepted/);
    expect(screen.queryByRole("button", { name: /I offered this/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Not interested/ })).toBeNull();
    expect(screen.queryByText("Your offers")).toBeNull();
  });

  it("marks an idea offered, looks again without it, and lists it", async () => {
    const { fetch, calls } = keeping(true);
    show(fetch);
    await findView();
    fireEvent.click(
      await screen.findByRole("button", { name: "I offered this: Wide One for Other Back" }),
    );
    await screen.findByText("Your offers");
    expect(calls).toContain(
      "PUT /trade-offers " +
        JSON.stringify({
          teamId: "2",
          label: "Rams",
          gives: ["w1"],
          gets: ["r2"],
          week: 9,
          yourWeekly: 2.5,
          theirWeekly: -1.2,
          status: "offered",
        }),
    );
    await screen.findByText(/You offered this\. No answer yet\./);
    expect(screen.getByText("No trade looks worth offering this week.")).toBeTruthy();
    expect(calls.filter((c) => c.includes("/trade-ideas"))).toHaveLength(2);
  });

  it("shows no number for an offer that holds a player we don't rate (#1685)", async () => {
    const { fetch } = keeping(true);
    const unjudged: LeagueFetch = async (url, init) => {
      const res = await fetch(url, init);
      if (!url.includes("/trade-offers") && !url.endsWith("/trade-ideas")) return res;
      const body = (await res.json()) as { offers?: OffersOut };
      const offers = body.offers?.offers.map((offer) => ({
        ...offer,
        gets: offer.gets.map((player) => ({ ...player, unrated: true })),
      }));
      return answer(res.status, offers ? { ...body, offers: { ...body.offers, offers } } : body);
    };
    show(unjudged);
    await findView();
    fireEvent.click(
      await screen.findByRole("button", { name: "I offered this: Wide One for Other Back" }),
    );
    await screen.findByText("Not judged");
    expect(screen.queryByText("a week planned")).toBeNull();
  });

  it("records the answer and takes a mark back", async () => {
    const { fetch, calls } = keeping(true);
    show(fetch);
    await findView();
    fireEvent.click(await screen.findByRole("button", { name: /Not interested: Wide One/ }));
    await screen.findByText(/You weren't interested\./);
    expect(calls.some((c) => c.includes('"status":"not_interested"'))).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await screen.findByRole("button", { name: /I offered this: Wide One/ });
    expect(calls).toContain(`DELETE /trade-offers/${"a".repeat(64)}`);
    expect(screen.queryByText("Your offers")).toBeNull();
    // offered, then the answer
    fireEvent.click(screen.getByRole("button", { name: /I offered this: Wide One/ }));
    fireEvent.click(await screen.findByRole("button", { name: "They accepted" }));
    await waitFor(() => expect(calls.some((c) => c.includes('"status":"accepted"'))).toBe(true));
  });

  /** As a keyboard does it: the button has the focus when it is pressed. */
  function press(button: HTMLElement): void {
    button.focus();
    fireEvent.click(button);
  }

  it("keeps the keyboard's place when a marked idea leaves the list", async () => {
    show(keeping(true).fetch);
    await findView();
    press(await screen.findByRole("button", { name: /Not interested: Wide One/ }));
    await screen.findByText(/You weren't interested\./);
    expect(document.activeElement?.textContent).toBe("Trades worth offering");
  });

  it("keeps the keyboard's place in the list of offers, and on the page once the list goes", async () => {
    show(keeping(true).fetch);
    await findView();
    press(await screen.findByRole("button", { name: /I offered this: Wide One/ }));
    press(await screen.findByRole("button", { name: "They accepted" }));
    await screen.findByText(/They accepted\./);
    expect(document.activeElement?.textContent).toBe("Your offers");
    // The last offer taken back: the list goes, heading and all.
    press(screen.getByRole("button", { name: "Undo" }));
    await screen.findByRole("button", { name: /I offered this: Wide One/ });
    expect(document.activeElement?.isConnected).toBe(true);
    expect(document.activeElement?.textContent).toBe("Trades worth offering");
  });

  it("keeps the keyboard's place when a checked trade is marked offered", async () => {
    const { fetch, calls } = keeping(true);
    show(fetch);
    await findView();
    fireEvent.click(
      await screen.findByRole("button", { name: "Check this trade: Wide One for Other Back" }),
    );
    await screen.findByText("What this trade changes");
    press(screen.getByRole("button", { name: /I offered this: Star Back for Other Back/ }));
    await waitFor(() => expect(calls.some((c) => c.startsWith("PUT"))).toBe(true));
    await waitFor(() => expect(document.activeElement?.textContent).toMatch(/^Send it to /));
  });

  it("leaves the keyboard on the button when the mark can't be saved, and a tap alone", async () => {
    show(keeping(true, 403).fetch);
    await findView();
    const button = await screen.findByRole("button", { name: /I offered this: Wide One/ });
    press(button);
    await screen.findByText("Offers are kept for signed-in accounts only.");
    expect(document.activeElement).toBe(button);
    cleanup();
    show(keeping(true).fetch);
    await findView();
    // A tap in Safari focuses nothing: no ring may appear on the heading.
    fireEvent.click(await screen.findByRole("button", { name: /Not interested: Wide One/ }));
    await screen.findByText(/You weren't interested\./);
    expect(document.activeElement).toBe(document.body);
  });

  it("offers 'I offered this' once for a trade analyzed here", async () => {
    const { fetch, calls } = keeping(true);
    show(fetch);
    await findView();
    fireEvent.click(
      await screen.findByRole("button", { name: "Check this trade: Wide One for Other Back" }),
    );
    await screen.findByText("What this trade changes");
    const buttons = screen.getAllByRole("button", {
      name: /I offered this: Star Back for Other Back/,
    });
    expect(buttons).toHaveLength(1);
    fireEvent.click(buttons[0]!);
    await waitFor(() =>
      expect(calls.some((c) => c.startsWith("PUT") && c.includes('"yourWeekly":-5'))).toBe(true),
    );
    const put = calls.find((c) => c.startsWith("PUT"))!;
    expect(put).toContain('"gives":["r1"]');
    expect(put).toContain('"theirWeekly":5');
  });

  it("says so when the offer can't be saved", async () => {
    show(keeping(true, 403).fetch);
    await findView();
    fireEvent.click(await screen.findByRole("button", { name: /I offered this: Wide One/ }));
    await waitFor(() =>
      expect(document.body.textContent).toContain("Offers are kept for signed-in accounts only."),
    );
  });

  it("keeps the list when the ideas are hidden, so an open offer can still be answered", async () => {
    const { fetch, calls } = keeping(true, 200, true, true);
    show(fetch);
    await findView();
    await screen.findByText("Your offers");
    expect(screen.queryByText("Trades worth offering")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "They said no" }));
    await waitFor(() => expect(calls.some((c) => c.includes('"status":"refused"'))).toBe(true));
    await screen.findByText(/They said no\./);
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(calls).toContain(`DELETE /trade-offers/${"a".repeat(64)}`));
  });

  it("shows a failed save in the list when the ideas are hidden", async () => {
    show(keeping(true, 403, true, true).fetch);
    await findView();
    fireEvent.click(await screen.findByRole("button", { name: "They accepted" }));
    await screen.findByText("Offers are kept for signed-in accounts only.");
    expect(screen.getByText("Your offers")).toBeTruthy();
  });

  it("shows nothing for hidden ideas when there are no offers", async () => {
    show(keeping(true, 200, true, false).fetch);
    await findView();
    await waitFor(() => expect(screen.queryByRole("button", { name: "Find a trade" })).toBeNull());
    expect(screen.queryByText("Your offers")).toBeNull();
  });

  it("keeps the list while the ideas can't be loaded", async () => {
    let calls = 0;
    const inner = keeping(true, 200, false, true).fetch;
    const fetch: LeagueFetch = (url, init) => {
      if (url.endsWith("/trade-ideas")) {
        calls += 1;
        if (calls > 1) return Promise.resolve(answer(503, { detail: "x" }));
      }
      return inner(url, init);
    };
    show(fetch);
    await findView();
    fireEvent.click(await screen.findByRole("button", { name: "They accepted" }));
    await screen.findByText("We couldn't look for trades just now.");
    expect(screen.getByText("Your offers")).toBeTruthy();
  });

  it("never says the app sends an offer", async () => {
    const { fetch } = keeping(true);
    show(fetch);
    await findView();
    fireEvent.click(await screen.findByRole("button", { name: /I offered this: Wide One/ }));
    await screen.findByText("Your offers");
    expect(document.body.textContent).not.toMatch(
      /(we|the app|it|this page) (will |can )?(send|sends|submit|submits|make|makes) (the |your |an? )?(offer|trade)/i,
    );
    expect(document.body.textContent).toContain("nothing is sent to your league");
    expect(idea.label).toBe("Rams");
  });
});

describe("checking an offer you received (#946)", () => {
  function open(ideas: TradeIdeasOut, analysis: TradeAnalysisOut = ANALYSIS) {
    const fetchFn: LeagueFetch = (url) =>
      Promise.resolve(
        answer(
          200,
          url.endsWith("/trade-analysis")
            ? analysis
            : url.endsWith("/trade-ideas")
              ? ideas
              : TRADE_LEAGUE,
        ),
      );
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
  }

  it("says what the trade does for you in words", () => {
    expect([12.5, 0.5].map(verdictWords)).toEqual(["Better for you", "Better for you"]);
    expect([-3, -0.5].map(verdictWords)).toEqual(["Worse for you", "Worse for you"]);
    expect([0.49, -0.49].map(verdictWords)).toEqual(["About even for you", "About even for you"]);
  });

  it("words the odds so the gap between the teams is not read as your gain", () => {
    const line = confidenceLine(ANALYSIS, "1");
    expect(line).toBe(
      "In past trades this lopsided, the side ahead (here Rams) came out ahead 79% of the time.",
    );
    expect(line).not.toMatch(/ahead by/);
    const even = { favoured: "1", gap: 3, rate: 0.549 };
    expect(confidenceLine({ ...ANALYSIS, confidence: even }, "1")).toBe(
      "Close to even. Real trades this close went the way the number said only 55% of the time: about a coin flip.",
    );
    // the other team's side is "you" too when you are second
    expect(confidenceLine(ANALYSIS, "2")).toBe(
      "In past trades this lopsided, the side ahead (here you) came out ahead 79% of the time.",
    );
    // neither side yours: as before, with team names
    expect(confidenceLine(ANALYSIS, null)).toBe(confidenceLine(ANALYSIS));
    expect(confidenceLine(ANALYSIS)).toMatch(/^Rams is ahead by 75 points on this number/);
    expect(confidenceLine(ANALYSIS, "9")).toBe(confidenceLine(ANALYSIS));
  });

  it("names the side ahead, so the odds are not read as yours when both teams gain or lose", () => {
    const sides = (you: number, them: number) =>
      [side({ value: you }), side({ teamId: "2", label: "Rams", value: them })] as const;
    const odds = (favoured: string) => ({ favoured, gap: 20, rate: 0.61 });
    // both gain, they are ahead
    const theyAhead = { ...ANALYSIS, sides: sides(3, 23), confidence: odds("2") };
    expect(confidenceLine(theyAhead, "1")).toBe(
      "In past trades this lopsided, the side ahead (here Rams) came out ahead 61% of the time.",
    );
    // both gain, you are ahead
    const youAhead = { ...ANALYSIS, sides: sides(23, 3), confidence: odds("1") };
    expect(confidenceLine(youAhead, "1")).toBe(
      "In past trades this lopsided, the side ahead (here you) came out ahead 61% of the time.",
    );
    // both lose, you are ahead, then they are
    const bothLose = { ...ANALYSIS, sides: sides(-3, -23), confidence: odds("1") };
    expect(confidenceLine(bothLose, "1")).toContain("the side ahead (here you)");
    expect(confidenceLine({ ...bothLose, confidence: odds("2") }, "1")).toContain("(here Rams)");
  });

  it("opens on the check, with a switch to the ideas only while there are some", async () => {
    open(IDEAS);
    await sidesReady();
    const find = await screen.findByRole("button", { name: "Find a trade" });
    expect(screen.getByRole("button", { name: "Check a trade" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
    fireEvent.click(find);
    expect(find.getAttribute("aria-pressed")).toBe("true");
    expect(document.querySelector("[data-analyze]")).toBeNull();
    cleanup();
    sessionStorage.clear();
    open({ ...IDEAS, hidden: true, ideas: [] });
    await sidesReady();
    await findView();
    await waitFor(() => expect(screen.queryByRole("button", { name: "Find a trade" })).toBeNull());
    expect(screen.getByRole("heading", { name: "You give" })).toBeTruthy();
  });

  it("gives focus back to Add a player when the roster closes, and filters by name", async () => {
    open(IDEAS);
    await screen.findByRole("heading", { name: "You give" });
    // the roster is there from the start: close it once someone is chosen, then open it again
    fireEvent.click(screen.getByLabelText(/Star Back/));
    fireEvent.click(screen.getAllByRole("button", { name: "Done" })[0]!);
    fireEvent.click(screen.getByLabelText(/Other Back/));
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    const add = screen.getByRole("button", { name: "Add a player: You give" });
    fireEvent.click(add);
    fireEvent.input(screen.getByRole("searchbox", { name: "Search players: You give" }), {
      target: { value: "wide" },
    });
    expect(screen.getAllByRole("checkbox")).toHaveLength(1);
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.queryByRole("checkbox")).toBeNull();
    await waitFor(() =>
      expect(document.activeElement?.getAttribute("aria-label")).toBe("Add a player: You give"),
    );
    fireEvent.click(screen.getByRole("button", { name: "Remove Wide One" }));
    expect(screen.queryByRole("button", { name: "Remove Wide One" })).toBeNull();
  });

  it("shows what is picked over the answer once each side has a player", async () => {
    open(IDEAS);
    await sidesReady();
    expect(screen.queryByText(/ for /, { selector: ".otl-picked" })).toBeNull();
    fireEvent.click(screen.getByLabelText(/Star Back/));
    expect(screen.queryByText(/ for /, { selector: ".otl-picked" })).toBeNull(); // only one side so far
    fireEvent.click(screen.getByLabelText(/Other Back/));
    expect(screen.getByText("Star Back for Other Back")).toBeTruthy();
    // The class the app bar lifts it over itself by (ui/SiteNav.tsx).
    expect(document.querySelector(".otl-analyze-bar.otl-picking")).not.toBeNull();
    fireEvent.click(screen.getByLabelText(/Hurt Guy/));
    expect(screen.getByText("Star Back for Other Back, Hurt Guy")).toBeTruthy();
  });

  it("starts the result with your side, named as yours", async () => {
    open(IDEAS);
    await sidesReady();
    fireEvent.click(screen.getByLabelText(/Star Back/));
    fireEvent.click(screen.getByLabelText(/Other Back/));
    await screen.findByText("What this trade changes");
    expect(screen.getByText("Worse for you")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Little Lambs (you)" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Rams" })).toBeTruthy();
    expect(
      screen.getAllByRole("heading", { name: "You get" }).at(-1)?.parentElement?.textContent,
    ).toMatch(/^You getOther Back/);
    // the notes below stay
    expect(screen.getByText(/Estimate, not a promise/)).toBeTruthy();
  });

  it("words it as before with team names when neither side is yours", async () => {
    const neither = {
      ...TRADE_LEAGUE,
      teams: [{ ...TRADE_LEAGUE.teams[0]!, mine: false }, TRADE_LEAGUE.teams[1]!],
    };
    const fetchFn: LeagueFetch = (url) =>
      Promise.resolve(answer(200, url.endsWith("/trade-analysis") ? ANALYSIS : neither));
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
    await sidesReady();
    fireEvent.click(screen.getByLabelText(/Star Back/));
    fireEvent.click(screen.getByLabelText(/Other Back/));
    expect(screen.getByText("Little Lambs: Star Back for Other Back")).toBeTruthy();
    await screen.findByText(/^Rams is ahead by 75 points/, { selector: ".otl-trade-confidence" });
    expect(screen.getByRole("heading", { name: "Little Lambs" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: /\(you\)/ })).toBeNull();
    expect(screen.getAllByText(/^Gets/).length).toBe(2);
    expect(screen.queryByText(/^You get/)).toBeNull();
  });

  it("starts with you when your team is the second side of the trade", async () => {
    open(IDEAS);
    await sidesReady();
    // pick the Rams on the left: Little Lambs (you) moves to the right
    fireEvent.change(screen.getAllByRole("combobox")[0]!, { target: { value: "2" } });
    fireEvent.click(screen.getByLabelText(/Other Back/));
    fireEvent.click(screen.getByLabelText(/Star Back/));
    expect(screen.getByText("Rams: Other Back for Star Back")).toBeTruthy();
    await screen.findByText("What this trade changes");
    expect(screen.getByText("Worse for you")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Little Lambs (you)" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Rams" })).toBeTruthy();
    expect(
      screen.getAllByRole("heading", { name: "You get" }).at(-1)?.parentElement?.textContent,
    ).toMatch(/^You getOther Back/);
  });
});

describe("opening the tab (#1445)", () => {
  const ROW = "Not sure? See trades worth offering";
  const offer: OfferOut = {
    id: "b".repeat(64),
    teamId: "2",
    label: "Rams",
    gives: [p("w1", "Wide One", "WR", 80)],
    gets: [p("r2", "Other Back", "RB", 90)],
    week: 9,
    yourWeekly: 2.5,
    theirWeekly: -1.2,
    status: "offered",
    at: "2026-12-20T12:00:00Z",
  };

  function open(
    league: TradeLeagueOut = TRADE_LEAGUE,
    offers: OffersOut = { available: false, offers: [] },
    ideas: TradeIdeasOut = IDEAS,
  ) {
    const urls: string[] = [];
    const fetchFn: LeagueFetch = (url) => {
      urls.push(url);
      if (url.includes("/trade-offers")) return Promise.resolve(answer(200, offers));
      if (url.endsWith("/trade-ideas")) return Promise.resolve(answer(200, ideas));
      if (url.endsWith("/trade-analysis")) return Promise.resolve(answer(200, ANALYSIS));
      return Promise.resolve(answer(200, league));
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
    return urls;
  }
  const ready = () => screen.findByRole("heading", { name: "You give" });
  const searches = () =>
    screen.queryAllByRole("searchbox").map((el) => el.getAttribute("aria-label"));
  const asked = (urls: string[]) => urls.filter((u) => u.endsWith("/trade-ideas"));

  /** A phone: there is room for one roster. */
  function phone() {
    vi.stubGlobal("matchMedia", () => ({ matches: false }));
  }
  afterEach(() => vi.unstubAllGlobals());

  it("on a phone shows your roster at once, without the keyboard, and asks for no ideas", async () => {
    phone();
    const urls = open();
    await ready();
    expect(searches()).toEqual(["Search players: You give"]);
    expect(document.activeElement).toBe(document.body);
    expect(screen.queryByRole("button", { name: "Done" })).toBeNull();
    expect(screen.getByText("Pick who you'd give, then who you'd get")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Add a player: You get" })).toBeTruthy();
    expect(screen.getByRole("button", { name: ROW })).toBeTruthy();
    expect(document.querySelector("[data-analyze]")).toBeNull();
    await new Promise((r) => setTimeout(r, 20));
    expect(asked(urls)).toEqual([]);
  });

  it("on a laptop shows both rosters, each with its own search", async () => {
    open();
    await ready();
    expect(searches()).toEqual(["Search players: You give", "Search players: You get"]);
    expect(document.activeElement).toBe(document.body);
  });

  it("keeps the roster through the first pick, and shows the bar once each side has one", async () => {
    phone();
    open();
    await ready();
    fireEvent.click(screen.getByLabelText(/Star Back/));
    expect(searches()).toEqual(["Search players: You give"]);
    expect(screen.queryByRole("button", { name: ROW })).toBeNull();
    expect(screen.queryByText("Pick who you'd give, then who you'd get")).toBeNull();
    expect(document.querySelector("[data-analyze]")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    // What is still missing is said where it is added.
    expect(screen.getByText("Now pick who you'd get")).toBeTruthy();
    const add = screen.getByRole("button", { name: "Add a player: You get" });
    fireEvent.click(add);
    // a roster opened by a tap takes focus
    expect(document.activeElement?.getAttribute("aria-label")).toBe("Search players: You get");
    fireEvent.click(screen.getByLabelText(/Other Back/));
    expect(document.querySelector("[data-analyze]")).not.toBeNull();
  });

  /** Three teams, the third holding a namesake of the second's back. */
  const THREE: TradeLeagueOut = {
    ...TRADE_LEAGUE,
    teams: [
      ...TRADE_LEAGUE.teams,
      {
        ...TRADE_LEAGUE.teams[1]!,
        teamId: "3",
        label: "Bears",
        reserve: [],
        players: [p("r3", "Other Back", "RB", 70)],
      },
    ],
  };
  const search = (side: string, words: string) =>
    fireEvent.input(screen.getByRole("searchbox", { name: `Search players: ${side}` }), {
      target: { value: words },
    });
  const teamOf = (side: string) =>
    screen.getByRole<HTMLSelectElement>("combobox", { name: `${side}: team` }).value;

  it("finds a player on any team and chooses him and his team in one tap (#1608)", async () => {
    open(THREE);
    await ready();
    fireEvent.click(screen.getByLabelText(/Star Back/));
    search("You get", "o");
    expect(screen.queryByText("On other teams")).toBeNull();
    search("You get", "zz");
    expect(screen.getByText("Nobody by that name on any other team.")).toBeTruthy();
    search("You get", "other b");
    expect(screen.getByText(/^\d+ on this team, 1 on other teams$/)).toBeTruthy();
    // The chosen team's man first, the namesake under his own team's name.
    expect(screen.getByText("On other teams")).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: /Other Back.*Bears/ }));
    expect(teamOf("You get")).toBe("3");
    expect(screen.getByRole<HTMLInputElement>("checkbox", { name: /Other Back/ }).checked).toBe(
      true,
    );
    expect(document.querySelector("[data-analyze]")).not.toBeNull();
    // "You give" is kept, the new team is said, and the keyboard stays in the search.
    expect(screen.getByRole<HTMLInputElement>("checkbox", { name: /Star Back/ }).checked).toBe(
      true,
    );
    expect(screen.getByText("You get: Bears · 3-5. Other Back chosen.")).toBeTruthy();
    expect(document.activeElement?.getAttribute("aria-label")).toBe("Search players: You get");
    // With someone chosen the search stays inside his team.
    search("You get", "hurt");
    expect(screen.queryByText("On other teams")).toBeNull();
    expect(
      screen.getByText(
        "Nobody by that name on this team. Remove Other Back to look through the league.",
      ),
    ).toBeTruthy();
  });

  it("looks through the league only for the side you get", async () => {
    open(THREE);
    await ready();
    search("You give", "other");
    expect(screen.queryByText("On other teams")).toBeNull();
  });

  it("goes back to the first look when everything is removed", async () => {
    phone();
    open();
    await ready();
    fireEvent.click(screen.getByLabelText(/Star Back/));
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(searches()).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Remove Star Back" }));
    await waitFor(() => expect(searches()).toEqual(["Search players: You give"]));
    expect(screen.getByRole("button", { name: ROW })).toBeTruthy();
  });

  it("opens the ideas from the row, and only then asks for them", async () => {
    phone();
    const urls = open();
    await ready();
    fireEvent.click(screen.getByRole("button", { name: ROW }));
    await screen.findByText(/can't tell whether yours will be accepted/);
    expect(asked(urls)).toHaveLength(1);
    expect(document.activeElement?.textContent).toBe("Trades worth offering");
    // switching back and forth asks nothing again
    fireEvent.click(screen.getByRole("button", { name: "Check a trade" }));
    fireEvent.click(screen.getByRole("button", { name: "Find a trade" }));
    expect(asked(urls)).toHaveLength(1);
  });

  it("fills both sides from an idea, with no rosters open", async () => {
    open();
    await ready();
    fireEvent.click(screen.getByRole("button", { name: ROW }));
    fireEvent.click(await screen.findByRole("button", { name: /^Check this trade/ }));
    await screen.findByRole("button", { name: "Remove Wide One" });
    expect(screen.getByRole("button", { name: "Remove Other Back" })).toBeTruthy();
    await waitFor(() => expect(searches()).toEqual([]));
    await screen.findByText("What this trade changes");
    expect(screen.queryByRole("button", { name: "Analyze trade" })).toBeNull();
  });

  it("after the deadline says so, offers no ideas, and keeps the person's offers", async () => {
    const urls = open({ ...TRADE_LEAGUE, deadlineWeek: 8 }, { available: true, offers: [offer] });
    await ready();
    expect(screen.getByText("Your league's trade deadline has passed.")).toBeTruthy();
    await screen.findByText("Your offers");
    expect(urls).toContain(`${SERVER}/api/v1/sleeper/leagues/${LEAGUE}/trade-offers?team=1`);
    expect(screen.queryByRole("button", { name: ROW })).toBeNull();
    expect(screen.queryByRole("button", { name: "Find a trade" })).toBeNull();
    expect(searches()).toHaveLength(2);
    expect(asked(urls)).toEqual([]);
  });

  it("offers no ideas where players are kept", async () => {
    const urls = open({ ...TRADE_LEAGUE, keepsPlayers: true });
    await ready();
    expect(screen.queryByRole("button", { name: ROW })).toBeNull();
    expect(screen.queryByRole("button", { name: "Find a trade" })).toBeNull();
    expect(asked(urls)).toEqual([]);
  });

  it("says why there are none when only the ideas' own answer knows", async () => {
    const unavailable = "Too few weeks are left for a trade to pay off.";
    open(TRADE_LEAGUE, undefined, { ...IDEAS, hidden: true, ideas: [], unavailable });
    await ready();
    fireEvent.click(screen.getByRole("button", { name: ROW }));
    const why = await screen.findByText(`No trade ideas right now. ${unavailable}`);
    // The ideas' heading had the focus and is gone.
    await vi.waitFor(() => expect(document.activeElement).toBe(why));
    expect(screen.getByRole("heading", { name: "You give" })).toBeTruthy();
  });

  it("can mark an analyzed trade without ever opening the ideas", async () => {
    const urls = open(TRADE_LEAGUE, { available: true, offers: [] });
    await ready();
    fireEvent.click(screen.getByLabelText(/Star Back/));
    fireEvent.click(screen.getByLabelText(/Other Back/));
    await screen.findByRole("button", { name: /^I offered this/ });
    expect(asked(urls)).toEqual([]);
  });
});

describe("Try again on a wait that never ends (#1007)", () => {
  const sleeper = {
    serverUrl: SERVER,
    token: TOKEN,
    platform: "sleeper" as const,
    leagueId: LEAGUE,
    username: "me",
  };

  it("the trade calculator: the button at 15 seconds sends a second request", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval"] });
    try {
      const urls: string[] = [];
      const fetchFn: LeagueFetch = (url) => {
        urls.push(url);
        return new Promise(() => undefined);
      };
      render(<TradeAnalyzer {...sleeper} fetch={fetchFn} />);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(14_999);
      });
      expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1);
      });
      fireEvent.click(screen.getByRole("button", { name: "Try again" }));
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(urls).toHaveLength(2);
    } finally {
      vi.useRealTimers();
    }
  });

  it("the trade ideas: the button at 15 seconds sends a second request", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval"] });
    try {
      const ideas: string[] = [];
      const fetchFn: LeagueFetch = (url) => {
        if (url.includes("/trade-league")) return Promise.resolve(answer(200, TRADE_LEAGUE));
        if (url.includes("/trade-ideas")) {
          ideas.push(url);
          return new Promise(() => undefined);
        }
        return Promise.resolve(answer(404));
      };
      render(<TradeAnalyzer {...sleeper} fetch={fetchFn} />);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(ideas).toHaveLength(0);
      fireEvent.click(screen.getByRole("button", { name: "Find a trade" }));
      await act(async () => {
        await vi.advanceTimersByTimeAsync(15_000);
      });
      expect(ideas).toHaveLength(1);
      fireEvent.click(screen.getByRole("button", { name: "Try again" }));
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(ideas).toHaveLength(2);
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("from a trade to an offer (#1471)", () => {
  const BETTER: TradeAnalysisOut = {
    ...ANALYSIS,
    confidence: { favoured: "1", gap: 25, rate: 0.6 },
    sides: [
      side({
        gives: [p("w1", "Wide One", "WR", 80), p("r1", "Star Back", "RB", 120)],
        gets: [p("r2", "Other Back", "RB", 90)],
        value: 17.4,
      }),
      side({ teamId: "2", label: "Rams", value: -6.2 }),
    ],
  };

  /** Ticks one player a side and presses the button. */
  async function open(
    opts: {
      analysis?: TradeAnalysisOut | number;
      platform?: "sleeper" | "espn";
      check?: boolean;
    } = {},
  ) {
    const { analysis = BETTER, platform = "sleeper" } = opts;
    const fetch: LeagueFetch = (url, init) => {
      if (url.endsWith("/trade-analysis")) {
        return Promise.resolve(
          typeof analysis === "number" ? answer(analysis) : answer(200, analysis),
        );
      }
      if (url.includes("/trade-offers")) {
        return Promise.resolve(
          init.method === "PUT" ? answer(200) : answer(200, { available: true, offers: [] }),
        );
      }
      return Promise.resolve(answer(200, TRADE_LEAGUE));
    };
    render(
      <TradeAnalyzer
        serverUrl={SERVER}
        fetch={fetch}
        token={TOKEN}
        platform={platform}
        leagueId={platform === "espn" ? "123" : LEAGUE}
        username="me_user"
      />,
    );
    await sidesReady();
    choose("Star Back", "Other Back");
  }

  const shown = () => screen.findByText("What this trade changes");

  it("offers to check again only after a failure", async () => {
    await open({ analysis: 500 });
    await screen.findByRole("alert");
    expect(screen.getByRole("button", { name: "Check again" })).toBeTruthy();
    expect(document.querySelector("[data-analyze]")?.textContent).toContain("Not checked");
    expect(screen.getByRole("button", { name: "Remove Star Back" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Next" })).toBeNull();
  });

  it("clears the answer and the row when a player changes", async () => {
    await open();
    await shown();
    fireEvent.click(screen.getByRole("button", { name: "Remove Star Back" }));
    expect(screen.queryByText("What this trade changes")).toBeNull();
    expect(screen.queryByRole("heading", { name: "Next" })).toBeNull();
  });

  it.each([
    ["sleeper", "Open Sleeper", `https://sleeper.com/leagues/${LEAGUE}/team`],
    ["espn", "Open ESPN", "https://fantasy.espn.com/football/team?leagueId=123"],
  ] as const)("links to the %s league in a new tab", async (platform, name, href) => {
    await open({ platform });
    await shown();
    const link = screen.getByRole<HTMLAnchorElement>("link", { name });
    expect(link.href).toBe(href);
    expect(link.target).toBe("_blank");
    expect(link.dataset.kind).toBe("primary");
  });

  it("copies one plain sentence", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    try {
      await open();
      await shown();
      fireEvent.click(screen.getByRole("button", { name: "Copy the offer" }));
      await screen.findByRole("button", { name: "Copied" });
      expect(writeText).toHaveBeenCalledWith(
        "I'll give you Wide One and Star Back for Other Back.",
      );
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it.each([
    ["no clipboard", {}],
    ["a blocked clipboard", { clipboard: { writeText: () => Promise.reject(new Error("no")) } }],
  ])("shows the sentence, selected, with %s", async (_, nav) => {
    vi.stubGlobal("navigator", nav);
    const selected = vi.spyOn(HTMLTextAreaElement.prototype, "select");
    try {
      await open();
      await shown();
      fireEvent.click(screen.getByRole("button", { name: "Copy the offer" }));
      const box = await screen.findByRole<HTMLTextAreaElement>("textbox", {
        name: "The offer, ready to copy",
      });
      expect(box.value).toBe("I'll give you Wide One and Star Back for Other Back.");
      await waitFor(() => expect(selected).toHaveBeenCalled());
    } finally {
      selected.mockRestore();
      vi.unstubAllGlobals();
    }
  });

  it("lists one, two or three names", () => {
    const you = (...names: string[]) =>
      offerSentence(
        side({ gives: names.map((n) => p(n, n, "WR", 1)), gets: [p("x", "X", "RB", 1)] }),
      );
    expect(you("A")).toBe("I'll give you A for X.");
    expect(you("A", "B")).toBe("I'll give you A and B for X.");
    expect(you("A", "B", "C")).toBe("I'll give you A, B and C for X.");
  });

  it("makes 'I offered this' the next step only once the person is back", async () => {
    await open();
    await shown();
    const offered = () => screen.getByRole("button", { name: /^I offered this/ });
    const link = () => screen.getByRole("link", { name: "Open Sleeper" });
    const see = (state: DocumentVisibilityState) => {
      vi.spyOn(document, "visibilityState", "get").mockReturnValue(state);
      void act(() => {
        document.dispatchEvent(new Event("visibilitychange"));
      });
    };
    try {
      see("visible");
      expect(offered().dataset.kind).toBeUndefined();
      link().addEventListener("click", (e) => e.preventDefault());
      fireEvent.click(link());
      see("hidden");
      expect(offered().dataset.kind).toBeUndefined();
      see("visible");
      expect(offered().dataset.kind).toBe("primary");
      expect(link().dataset.kind).toBeUndefined();
    } finally {
      vi.restoreAllMocks();
    }
  });

  it("has no amber button for a trade worse for you", async () => {
    await open({ analysis: ANALYSIS });
    await shown();
    expect(screen.getByRole("link", { name: "Open Sleeper" }).dataset.kind).toBeUndefined();
    expect(document.querySelector('.otl-send [data-kind="primary"]')).toBeNull();
  });

  it.each([
    ["sleeper", "Sleeper"],
    ["espn", "ESPN"],
  ] as const)(
    "says how to send it, and where one sent to you is answered (%s)",
    async (platform, site) => {
      await open({ platform });
      await shown();
      expect(screen.getByRole("heading", { name: /^Send it to / })).toBeTruthy();
      expect(document.querySelector(".otl-send-lists")?.textContent).toContain("You get");
      expect(document.querySelectorAll(".otl-send-steps li")).toHaveLength(3);
      expect(screen.getByText("They sent you this? How to answer it")).toBeTruthy();
      expect(screen.getByText(`Answer it in ${site}.`)).toBeTruthy();
    },
  );

  it.each([
    ["better", 17.4],
    ["worse", -17.4],
    ["about even", 0.2],
  ])("says your own numbers once when the trade is %s for you", async (_, value) => {
    const [you, them] = BETTER.sides;
    await open({ analysis: { ...BETTER, sides: [{ ...you!, value }, them!] } });
    await shown();
    const [mine, theirs] = document.querySelectorAll(".otl-trade-side");
    expect(mine!.querySelector(".otl-change")).toBeNull();
    expect(mine!.textContent).toContain("You get");
    expect(theirs!.querySelector(".otl-change")).toBeTruthy();
    expect(document.querySelectorAll(".otl-verdict .otl-change")).toHaveLength(1);
  });

  it("keeps both teams' numbers for a trade between two others", async () => {
    const others = { ...ANALYSIS, sides: [side({ teamId: "2" }), side({ teamId: "3" })] };
    await open({ analysis: others });
    await shown();
    expect(document.querySelectorAll(".otl-half-team .otl-change")).toHaveLength(2);
  });

  it("has no send row for a trade your team gives nothing in", async () => {
    const others = { ...ANALYSIS, sides: [side({ teamId: "2" }), side({ teamId: "3" })] };
    await open({ analysis: others });
    await shown();
    expect(screen.queryByRole("heading", { name: "Next" })).toBeNull();
    expect(screen.queryByRole("link", { name: /^Offer it on/ })).toBeNull();
  });

  it("puts no hyphen before a number anywhere on the tab", async () => {
    await open();
    await shown();
    expect(screen.getByText("−6.2, next 6 weeks")).toBeTruthy();
    // a record ("6-2") and a name keep theirs: only a minus written as a hyphen counts
    expect(document.body.textContent).not.toMatch(/(?<![0-9A-Za-z])-\d/);
  });
});

describe("an ESPN league's teams", () => {
  it("are asked for after the season too, except to make a trade", async () => {
    const asked: string[] = [];
    const fetch = (url: string) => {
      asked.push(url.slice(url.indexOf("/trade-league")));
      return Promise.resolve({ status: 404, json: () => Promise.resolve({}) });
    };
    await loadTradeLeague(fetch, "https://ontheclock.example", "k", "espn", "123", null);
    await loadTradeLeague(
      fetch,
      "https://ontheclock.example",
      "k",
      "espn",
      "123",
      null,
      100,
      false,
      true,
    );
    expect(asked).toEqual(["/trade-league?rosters=true", "/trade-league"]);
  });
});

describe("the links under the offers (#2643)", () => {
  const chart = { name: "Trade values" };

  function show(platform: "sleeper" | "espn", status: number, body: unknown) {
    const fetch: LeagueFetch = () => Promise.resolve(answer(status, body));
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

  it.each(["sleeper", "espn"] as const)("offers the Trade chart on %s", async (platform) => {
    show(platform, 200, TRADE_LEAGUE);
    const link = await screen.findByRole("link", chart);
    expect(link.getAttribute("href")).toBe("/app/trade-chart/");
  });

  it("offers it to no one after the season", async () => {
    show("sleeper", 409, { detail: "The season is over." });
    await screen.findByText("The season is over.", { exact: false });
    expect(screen.queryByRole("link", chart)).toBeNull();
  });
});

describe("why an ESPN check differs from its idea", () => {
  const idea = IDEAS.ideas[0]!;
  const analysis = (value: number, dropped: readonly string[] = []): TradeAnalysisOut => ({
    ...ANALYSIS,
    weeksCounted: 1,
    sides: [
      { ...ANALYSIS.sides[0]!, value, dropped: dropped.map((id) => p(id, id, "RB", 1)) },
      ANALYSIS.sides[1]!,
    ],
  });
  const mixed = "The idea mixed in our own estimate. This check uses ESPN's numbers alone.";

  it("says nothing when they agree, or when no idea led there", () => {
    expect(differsFrom(idea, analysis(idea.yourWeekly))).toBeNull();
    expect(differsFrom(null, analysis(99))).toBeNull();
  });

  it("says so at 0.1 or more, and that you choose the drop when that differs", () => {
    expect(differsFrom(idea, analysis(idea.yourWeekly + 0.1))).toBe(mixed);
    expect(differsFrom(idea, analysis(idea.yourWeekly, ["x"]))).toBe(
      `${mixed} You choose who to drop.`,
    );
  });
});

describe("the steps for sending", () => {
  it.each(["sleeper", "espn", "yahoo"] as const)("names the other team (%s)", (platform) => {
    const steps = sendSteps(platform, "Rams");
    expect(steps).toHaveLength(3);
    expect(steps.join(" ")).toContain("Rams");
  });
});

describe("sending a checked trade (#3177)", () => {
  function open(platform: "sleeper" | "espn", league: TradeLeagueOut = TRADE_LEAGUE) {
    const fetchFn: LeagueFetch = (url) => {
      if (url.endsWith("/trade-ideas")) return Promise.resolve(answer(200, IDEAS));
      if (url.endsWith("/trade-analysis")) return Promise.resolve(answer(200, ANALYSIS));
      return Promise.resolve(answer(200, league));
    };
    render(
      <TradeAnalyzer
        serverUrl={SERVER}
        fetch={fetchFn}
        token={TOKEN}
        platform={platform}
        leagueId={LEAGUE}
        username="me_user"
      />,
    );
  }
  async function checkIdea() {
    await findView();
    fireEvent.click(await screen.findByRole("button", { name: /^Check this trade:/ }));
    await screen.findByText("What this trade changes");
  }

  it("says why an ESPN check differs from the idea it came from", async () => {
    open("espn");
    await checkIdea();
    expect(await screen.findByRole("heading", { name: "Send it to Rams" })).toBeTruthy();
    expect(screen.getByText(/^The idea mixed in our own estimate/)).toBeTruthy();
  });

  it("says nothing of it on Sleeper", async () => {
    open("sleeper");
    await checkIdea();
    expect(await screen.findByRole("heading", { name: "Send it to Rams" })).toBeTruthy();
    expect(screen.queryByText(/The idea mixed/)).toBeNull();
  });

  it("gives no steps after the trade deadline", async () => {
    open("espn", { ...TRADE_LEAGUE, deadlineAt: "2020-11-01T00:00:00Z" });
    await sidesReady();
    choose("Star Back", "Other Back");
    await screen.findByText("What this trade changes");
    expect(await screen.findByRole("heading", { name: "Next" })).toBeTruthy();
    expect(document.querySelector(".otl-send-steps")).toBeNull();
    expect(screen.getByText("Is it their offer? Answer it in ESPN.")).toBeTruthy();
  });
});

describe("the way to Dynasty values takes the trade along (#3200)", () => {
  /** Sleeper's ids are numbers. */
  const numbered: TradeLeagueOut = {
    ...TRADE_LEAGUE,
    keepsPlayers: true,
    teams: TRADE_LEAGUE.teams.map((team, t) => ({
      ...team,
      players: team.players.map((player, i) => ({ ...player, playerId: `${t + 1}0${i}` })),
    })),
  };

  it("puts both sides in the link", async () => {
    render(
      <TradeAnalyzer
        serverUrl={SERVER}
        fetch={() => Promise.resolve(answer(200, numbered))}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        username="me_user"
        dynasty
      />,
    );
    await sidesReady();
    choose("Star Back", "Other Back");
    const link = await screen.findByRole("link", { name: "Check it with dynasty values" });
    await waitFor(() =>
      expect(link.getAttribute("href")).toMatch(/^\/app\/dynasty\/\?give=\d+&get=\d+#trade$/),
    );
    expect(sessionStorage.getItem(CARRY_KEY)).toContain("Star Back");
  });
});
