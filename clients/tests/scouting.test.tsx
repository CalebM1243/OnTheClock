import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LikelyPick, ScoutingReport } from "../src/core/api.gen";
import type { LeagueFetch } from "../src/league/load";
import { saveChoice, YAHOO_404, YAHOO_DOWN } from "../src/league/load";
import { rememberEspn, rememberPlatform, rememberYahoo } from "../src/site/league-link";
import { DEFAULT_SETUP, loadSetup, saveSetup } from "../src/site/league-setup";
import { loadScouting, looksLikeReport, shareText } from "../src/scouting/load";
import {
  likelyText,
  pickLabel,
  Report,
  ScoutingApp,
  seasonsText,
} from "../src/scouting/ScoutingApp";
import { NEEDS_HTTPS } from "../src/stats/load";
import REPORT_JSON from "./fixtures/scouting-report.json";

afterEach(cleanup);

const REPORT = REPORT_JSON as ScoutingReport;
const LEAGUE = "1180208371531350016";
const SERVER = "https://otc.example";

function memory(entries: Record<string, string> = {}) {
  const data = new Map(Object.entries(entries));
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    removeItem: (key: string) => void data.delete(key),
  };
}

/** A browser store with "Your league" already naming a Sleeper (or ESPN) league. */
function chosen(source: { kind: "sleeper" | "espn"; id: string }) {
  const storage = memory();
  saveSetup(storage, { ...DEFAULT_SETUP, source });
  return storage;
}

function answering(status: number, body: unknown): LeagueFetch & ReturnType<typeof vi.fn> {
  return vi.fn(() => Promise.resolve({ status, json: () => Promise.resolve(body) }));
}

describe("loadScouting", () => {
  it("reads a report with the key", async () => {
    const fetchFn = answering(200, REPORT);
    const result = await loadScouting(fetchFn, SERVER, "key-123", LEAGUE);
    expect(result).toEqual({ kind: "ok", report: REPORT });
    const [url, init] = fetchFn.mock.calls[0] as [string, { headers: Record<string, string> }];
    expect(url).toBe(`${SERVER}/api/v1/sleeper/leagues/${LEAGUE}/scouting`);
    expect(init.headers.Authorization).toBe("Bearer key-123");
  });

  it("asks for a key, and never sends one to an insecure server", async () => {
    expect(await loadScouting(answering(401, {}), SERVER, "", LEAGUE)).toEqual({
      kind: "needs-key",
      wrongKey: false,
    });
    expect(await loadScouting(answering(401, {}), SERVER, "bad", LEAGUE)).toEqual({
      kind: "needs-key",
      wrongKey: true,
    });
    const insecure = answering(401, {});
    const result = await loadScouting(insecure, "http://otc.example", "key", LEAGUE);
    expect(result).toEqual({ kind: "problem", message: NEEDS_HTTPS });
    const [, init] = insecure.mock.calls[0] as [string, { headers: Record<string, string> }];
    expect(init.headers.Authorization).toBeUndefined();
  });

  it("explains failures and never throws", async () => {
    const notFound = await loadScouting(answering(404, {}), SERVER, "k", LEAGUE);
    expect(notFound.kind === "problem" && notFound.message).toMatch(/wasn't found/);
    const down = await loadScouting(answering(503, {}), SERVER, "k", LEAGUE);
    expect(down.kind).toBe("problem");
    const odd = await loadScouting(answering(200, { leaguemates: "no" }), SERVER, "k", LEAGUE);
    expect(odd.kind === "problem" && odd.message).toMatch(/went wrong/);
    const thrown = vi.fn(() => Promise.reject(new Error("offline")));
    const gone = await loadScouting(thrown, SERVER, "k", LEAGUE);
    expect(gone.kind === "problem" && gone.message).toMatch(/We can't connect/);
  });

  it("gives up after the timeout", async () => {
    vi.useFakeTimers();
    const hanging: LeagueFetch = (_url, init) =>
      new Promise((_resolve, reject) =>
        init.signal?.addEventListener("abort", () => reject(new Error("aborted"))),
      );
    const pending = loadScouting(hanging, SERVER, "k", LEAGUE, 1000);
    await vi.advanceTimersByTimeAsync(1001);
    expect((await pending).kind).toBe("problem");
    vi.useRealTimers();
  });
});

describe("wording", () => {
  it("formats shares, picks and seasons", () => {
    expect(shareText(0.456)).toBe("46%");
    expect(shareText(0.001)).toBe("<1%");
    expect(shareText(0)).toBe("0%");
    expect(pickLabel({ pickNo: 3, round: 1, likely: [] }, 12)).toBe("1.03");
    expect(pickLabel({ pickNo: 22, round: 2, likely: [] }, 12)).toBe("2.10");
    expect(pickLabel({ pickNo: 22, round: 2, likely: [] }, 0)).toBe("Pick 22");
    expect(seasonsText(REPORT)).toBe("Read 2 past seasons of this league (2026, 2025).");
    expect(seasonsText({ ...REPORT, seasonsRead: [] })).toMatch(/No past drafts/);
    expect(
      likelyText({ playerId: "1", name: "A B", position: "RB", nflTeam: null, probability: 0.4 }),
    ).toBe("A B (RB) 40%");
  });

  it("accepts only report-shaped answers", () => {
    expect(looksLikeReport(REPORT)).toBe(true);
    expect(looksLikeReport(null)).toBe(false);
    expect(looksLikeReport({ ...REPORT, earlyRounds: "2" })).toBe(false);
  });
});

describe("a Yahoo league", () => {
  const YAHOO = "461000006288";
  const SAID = { detail: "What the server said." };
  const onYahoo = () => {
    const storage = memory();
    rememberPlatform(storage, "yahoo");
    rememberYahoo(storage, { leagueId: YAHOO, name: "Yahoo Friends" });
    return storage;
  };

  it("is scouted while it is the league chosen last, with Yahoo named as the source", async () => {
    const asked: string[] = [];
    const answer = answering(200, { ...REPORT, platform: "yahoo", earlyRounds: 0 });
    const fetchFn: LeagueFetch = (url, init) => {
      asked.push(url);
      return answer(url, init);
    };
    render(<ScoutingApp serverUrl={SERVER} storage={onYahoo()} fetch={fetchFn} />);
    await screen.findByRole("article", { name: "Gridiron Gang" });
    expect(asked.filter((url) => url.includes("scouting"))).toEqual([
      `${SERVER}/api/v1/yahoo/leagues/${YAHOO}/scouting`,
    ]);
    const row = screen.getByRole("region", { name: "Your league" });
    expect(within(row).getByText("Yahoo Friends")).toBeTruthy();
    expect(within(row).getByRole("button", { name: "Change" })).toBeTruthy();
    expect(
      screen.getByRole("link", { name: "Fantasy data provided by Yahoo Fantasy" }),
    ).toBeTruthy();
    expect(screen.queryByText(/who they may take first/)).toBeNull(); // no predicted picks yet
  });

  it("gives way to a league chosen later", async () => {
    const storage = onYahoo();
    rememberEspn(storage, "111");
    rememberPlatform(storage, "espn");
    render(<ScoutingApp serverUrl={SERVER} storage={storage} fetch={answering(200, REPORT)} />);
    await screen.findByRole("article", { name: "Gridiron Gang" });
    expect(screen.queryByText("Yahoo Friends")).toBeNull();
    expect(screen.queryByText("Fantasy data provided by Yahoo Fantasy")).toBeNull();
  });

  it("offers to connect Yahoo when it isn't connected", async () => {
    const fetchFn = answering(424, { detail: "Connect your Yahoo account first." });
    render(<ScoutingApp serverUrl={SERVER} storage={onYahoo()} fetch={fetchFn} />);
    expect(await screen.findByRole("link", { name: "Connect Yahoo" })).toBeTruthy();
  });

  it("says when Yahoo is down or the league is gone", async () => {
    const ask = (status: number) =>
      loadScouting(answering(status, SAID), SERVER, "", YAHOO, undefined, "yahoo");
    expect(await ask(503)).toEqual({ kind: "problem", message: YAHOO_DOWN });
    expect(await ask(404)).toEqual({ kind: "problem", message: YAHOO_404 });
  });

  it("says a league without an earlier draft has nothing yet, and never offers its own practice", async () => {
    const none = {
      ...REPORT,
      seasonsRead: [],
      leaguemates: REPORT.leaguemates.map((m) => ({
        ...m,
        seasons: 0,
        habits: [],
        earlyPicks: [],
      })),
    };
    render(<ScoutingApp serverUrl={SERVER} storage={onYahoo()} fetch={answering(200, none)} />);
    expect(await screen.findByText("No past drafts to learn from yet")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Practice draft" }).getAttribute("href")).toBe(
      "/app/practice/",
    );
  });
});

describe("ScoutingApp", () => {
  it("starts from the league picked on the League page and shows each leaguemate", async () => {
    const storage = memory();
    saveChoice(storage, { leagueId: LEAGUE, username: "someone" });
    const fetchFn = answering(200, REPORT);
    render(<ScoutingApp serverUrl={SERVER} storage={storage} fetch={fetchFn} />);
    const card = await screen.findByRole("article", { name: "Gridiron Gang" });
    // It stands in for this visit: nothing is saved by opening the page, and the bar says
    // the settings were not read from that league.
    expect(loadSetup(storage).source).toEqual({ kind: "typed" });
    expect(screen.getByText("Settings not read yet")).toBeTruthy();
    // How sure is said once, at the top; the rows say how each one drafts.
    screen.getByText("From 2 past drafts, so these are likely, not sure.");
    expect(within(card).queryByText(/confidence/, { selector: ".osc-under" })).toBeNull();
    expect(card.querySelector("summary .osc-under")?.textContent).toBe(
      "Reaches ahead of the usual pick",
    );
    expect(card.querySelector(".ots-team")?.getAttribute("data-letters")).toBe("GG");
    expect(within(card).getByText(/Takes a kicker earlier than the league/)).toBeTruthy();
    expect(within(card).getByText(/No pattern/)).toBeTruthy();
    expect(within(card).getByRole("heading", { name: "Likely picks" })).toBeTruthy();
    expect(
      within(card)
        .getAllByRole("heading", { level: 4 })
        .map((h) => h.textContent),
    ).toEqual(["1.01", "2.12"]);
    expect(within(card).getByRole("list", { name: "At 1.01" }).textContent).toContain("46%");
    // A manager with no history says so, and shows no habits.
    const newcomer = screen.getByRole("article", { name: "Sunday Funday" });
    expect(within(newcomer).getByText("No past drafts here")).toBeTruthy();
    expect(within(newcomer).queryByRole("list", { name: /habits/ })).toBeNull();
    expect(screen.getAllByRole("article")).toHaveLength(12);
  });

  it("reads the league set on another prep page", async () => {
    const fetchFn = answering(200, REPORT);
    render(
      <ScoutingApp
        serverUrl={SERVER}
        storage={chosen({ kind: "sleeper", id: LEAGUE })}
        fetch={fetchFn}
      />,
    );
    await screen.findByRole("heading", { name: /^Read 2 past seasons/ });
    expect(fetchFn.mock.calls.map((call) => call[0])).toContain(
      `${SERVER}/api/v1/sleeper/leagues/${LEAGUE}/scouting`,
    );
    // Its own league boxes are gone: the league is chosen in "Your league".
    expect(screen.queryByLabelText("Sleeper league link or ID")).toBeNull();
    expect(screen.queryByRole("group", { name: "Platform" })).toBeNull();
  });

  it("asks to choose a league when none is set, and reads nothing", () => {
    const fetchFn = answering(200, REPORT);
    render(<ScoutingApp serverUrl={SERVER} storage={memory()} fetch={fetchFn} />);
    expect(screen.getByText(/Choose your league above/)).toBeTruthy();
    // Only the bar looks at the kept ESPN leagues: nothing is scouted.
    expect(fetchFn.mock.calls.some((call) => String(call[0]).includes("scouting"))).toBe(false);
  });

  it("asks for a key and retries with it", async () => {
    const storage = chosen({ kind: "sleeper", id: LEAGUE });
    const fetchFn = vi.fn((_url: string, init: { headers: Record<string, string> }) =>
      Promise.resolve(
        init.headers.Authorization === "Bearer good-key"
          ? { status: 200, json: () => Promise.resolve(REPORT) }
          : { status: 401, json: () => Promise.resolve({}) },
      ),
    );
    render(<ScoutingApp serverUrl={SERVER} storage={storage} fetch={fetchFn as LeagueFetch} />);
    fireEvent.input(await screen.findByLabelText("Access key"), {
      target: { value: "good-key" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Use this key" }));
    await screen.findByRole("heading", { name: /^Read 2 past seasons/ });
  });

  it("shows a problem with a way to try again", async () => {
    const storage = chosen({ kind: "sleeper", id: LEAGUE });
    const fetchFn = answering(503, {});
    render(<ScoutingApp serverUrl={SERVER} storage={storage} fetch={fetchFn} />);
    await screen.findByRole("alert");
    const before = fetchFn.mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(fetchFn.mock.calls.length).toBeGreaterThan(before));
  });

  it("lists the report's notes", async () => {
    const storage = chosen({ kind: "sleeper", id: LEAGUE });
    const notes = ["Predicted picks appear once the league sets its draft order."];
    render(
      <ScoutingApp
        serverUrl={SERVER}
        storage={storage}
        fetch={answering(200, { ...REPORT, notes })}
      />,
    );
    expect(await screen.findByText(notes[0] ?? "")).toBeTruthy();
  });
});

describe("the closed rows", () => {
  const mates = (seasons: readonly number[]): ScoutingReport => ({
    ...REPORT,
    leaguemates: seasons.map((count, i) => ({
      ...REPORT.leaguemates[0]!,
      managerId: `m${i}`,
      teamName: `Team ${i + 1}`,
      teamSlot: i + 1,
      seasons: count,
      confidence: count === 1 ? "low" : "medium",
      confidenceText: count === 1 ? "1 season: low confidence" : "2 seasons: medium confidence",
      habits: [],
    })),
  });

  it("says how sure only on the rows with fewer drafts than most", () => {
    render(<Report report={mates([2, 2, 1, 0])} />);
    screen.getByText("From 2 past drafts, so these are likely, not sure.");
    expect(screen.getAllByText("1 season: low confidence")).toHaveLength(1);
    expect(screen.queryByText("2 seasons: medium confidence")).toBeNull();
    expect(screen.getAllByText("Drafts like the rest")).toHaveLength(3);
    expect(screen.getAllByText("No past drafts here")).toHaveLength(1);
  });

  it("says one past draft is a hint, once", () => {
    render(<Report report={mates([1, 1, 1])} />);
    screen.getByText("From 1 past draft, so take these as hints.");
    expect(screen.queryByText("1 season: low confidence")).toBeNull();
  });

  it("stands in two columns in draft order, your own open and ringed", () => {
    render(<Report report={mates([1, 1, 1, 1, 1])} mySlot={4} />);
    const names = (label: string) =>
      within(screen.getByRole("list", { name: label }))
        .getAllByRole("article")
        .map((row) => row.querySelector("h2")?.textContent);
    expect(names("Leaguemates")).toEqual(["Team 1", "Team 2", "Team 3"]);
    expect(names("More leaguemates")).toEqual(["Team 4 (you)", "Team 5"]);
    const mine = screen.getByRole("article", { name: "Team 4 (you)" });
    expect(mine.querySelector("details")?.open).toBe(true);
    expect(mine.querySelector(".ots-team")?.hasAttribute("data-mine")).toBe(true);
  });
});

describe("ESPN leagues", () => {
  const ESPN = "123456";
  const KEPT = [
    { leagueId: "999", season: 2026, readAt: "2026-12-15T00:00:00Z", teams: 10, slots: {} },
    { leagueId: ESPN, season: 2026, readAt: "2026-12-15T00:00:00Z", teams: 12, slots: {} },
  ];
  const READ_AT = "2026-12-16T00:00:00Z";
  const NOW = Date.parse("2026-12-16T03:00:00Z");

  function server(scouting: (id: string) => { status: number; body: unknown }, leagues = KEPT) {
    return vi.fn((url: string) => {
      const answer = url.endsWith("/api/v1/espn/leagues")
        ? { status: 200, body: leagues }
        : scouting(/espn\/leagues\/(\d+)\/scouting/.exec(url)?.[1] ?? "");
      return Promise.resolve({ status: answer.status, json: () => Promise.resolve(answer.body) });
    });
  }

  it("reads the report the extension sent for the league in Your league", async () => {
    const storage = chosen({ kind: "espn", id: ESPN });
    const fetchFn = server(() => ({
      status: 200,
      body: { ...REPORT, platform: "espn", earlyRounds: 0, readAt: READ_AT },
    }));
    render(
      <ScoutingApp
        serverUrl={SERVER}
        storage={storage}
        fetch={fetchFn as LeagueFetch}
        now={() => NOW}
      />,
    );
    await screen.findByRole("heading", { name: /^Read 2 past seasons/ });
    expect(
      screen.getByText(/Sent by the extension from the ESPN league page \(3 h old\)/),
    ).toBeTruthy();
    const urls = fetchFn.mock.calls.map((call) => call[0]);
    expect(urls).toContain(`${SERVER}/api/v1/espn/leagues/${ESPN}/scouting`);
    expect(screen.queryByLabelText("Sleeper league link or ID")).toBeNull();
    // Another league picked in the bar is the one read next.
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.click(await screen.findByRole("button", { name: /Use ESPN league 999/ }));
    await waitFor(() =>
      expect(fetchFn.mock.calls.map((call) => call[0])).toContain(
        `${SERVER}/api/v1/espn/leagues/999/scouting`,
      ),
    );
    expect(loadSetup(storage).source).toEqual({ kind: "espn", id: "999" });
  });

  it("says how to send a league when its drafts weren't", async () => {
    const storage = chosen({ kind: "espn", id: ESPN });
    const missing = server(() => ({ status: 404, body: {} }), KEPT.slice(0, 1));
    render(<ScoutingApp serverUrl={SERVER} storage={storage} fetch={missing as LeagueFetch} />);
    expect(await screen.findByRole("heading", { name: "No scouting report yet" })).toBeTruthy();
    expect(screen.getByText(/We haven't read this league's past drafts yet/)).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("loads an ESPN report from its own path", async () => {
    const fetchFn = answering(404, { detail: "not read yet" });
    const result = await loadScouting(fetchFn, SERVER, "k", ESPN, undefined, "espn");
    expect(fetchFn.mock.calls[0]?.[0]).toBe(`${SERVER}/api/v1/espn/leagues/${ESPN}/scouting`);
    expect(result.kind === "problem" && result.message).toMatch(/Open the league on ESPN/);
    const down = await loadScouting(
      answering(503, { detail: "x" }),
      SERVER,
      "k",
      ESPN,
      undefined,
      "espn",
    );
    expect(down).toEqual({
      kind: "problem",
      message: "Something went wrong on our side. Try again soon.",
    });
  });

  const newLeague = (names: readonly string[], more: Partial<ScoutingReport> = {}) => ({
    ...REPORT,
    seasonsRead: [],
    leaguemates: names.map((teamName, i) => ({
      ...REPORT.leaguemates[0]!,
      managerId: `m${i}`,
      teamName,
      teamSlot: null,
      seasons: 0,
      habits: [],
      noPattern: [],
      pastFirsts: [],
      earlyPicks: [],
    })),
    ...more,
  });
  const open = (kind: "sleeper" | "espn", report: ScoutingReport) =>
    render(
      <ScoutingApp
        serverUrl={SERVER}
        storage={chosen({ kind, id: LEAGUE })}
        fetch={answering(200, report)}
      />,
    );

  it("names no team at a pick before the draft order is set", async () => {
    const likely: LikelyPick[] = [
      { playerId: "1", name: "Ann Bee", position: "RB", nflTeam: "KC", probability: 0.4 },
    ];
    const openPicks = [1, 2, 3, 4].map((pickNo) => ({ pickNo, round: 1, likely }));
    open("sleeper", newLeague(["A Team", "B Team"], { openPicks }));
    const round = within(await screen.findByRole("region", { name: /^Round 1/ }));
    expect(round.getAllByText("Your draft order isn't set yet.")).toHaveLength(1);
    const rows = round.getAllByRole("listitem").map((row) => row.textContent);
    expect(rows[0]).toContain("1st pick");
    expect(rows[1]).toContain("2nd pick");
    expect(rows.join()).not.toMatch(/Team|1\.0/);
    // Nothing is known of any one team yet, so no list of teams.
    expect(screen.queryByRole("list", { name: "Leaguemates" })).toBeNull();
  });

  it("says why it is empty before a league's first draft, and what to do instead", async () => {
    open("sleeper", newLeague(["A", "B"]));
    await screen.findByRole("heading", { name: "No past drafts to learn from yet" });
    expect(screen.queryByRole("article")).toBeNull();
    expect(screen.queryByText("How this works")).toBeNull();
    const practice = screen.getByRole("link", { name: "Practice against this league" });
    expect(practice.getAttribute("href")).toBe(`/app/practice/?league=${LEAGUE}`);
    fireEvent.click(screen.getByRole("button", { name: "Choose another league" }));
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByLabelText("Sleeper league link")),
    );
  });

  it("carries an ESPN league to Practice and says how its past drafts get read", async () => {
    open("espn", newLeague(["A", "B"], { platform: "espn" }));
    expect(await screen.findByText(/open the league on ESPN in Chrome/)).toBeTruthy();
    const practice = screen.getByRole("link", { name: "Practice against this league" });
    expect(practice.getAttribute("href")).toBe(`/app/practice/?espn=${LEAGUE}`);
  });

  it("doesn't call a failed read a league without drafts", async () => {
    open("sleeper", newLeague(["A"], { notes: ["Past seasons could not be read (Timeout)."] }));
    await screen.findByRole("heading", { name: "Past drafts couldn't be read just now" });
    expect(screen.queryByText(/No past drafts/)).toBeNull();
  });

  /** A first-year league with a forecast: `teams` rows, each with its round 1 and 2 picks. */
  const forecast = (teams: number, more: Partial<ScoutingReport> = {}) => {
    const mates = Array.from({ length: teams }, (_, i) => ({
      ...REPORT.leaguemates[i % 12]!,
      managerId: `m${i}`,
      teamName: `Team ${i + 1}`,
      teamSlot: i + 1,
      seasons: 0,
      confidence: "none" as const,
      confidenceText: "No past drafts in this league",
      habits: [],
      noPattern: [],
      pastFirsts: [],
      earlyPicks: [i + 1, 2 * teams - i].map((pickNo, k) => ({
        ...REPORT.leaguemates[i % 12]!.earlyPicks[k]!,
        pickNo,
      })),
    }));
    return { ...REPORT, teams, seasonsRead: [], leaguemates: mates, ...more };
  };

  it.each([8, 14])("opens on the forecast in a first year with %i teams", async (teams) => {
    open("sleeper", forecast(teams));
    const round = await screen.findByRole("region", {
      name: "Round 1, likeliest player at each pick",
    });
    expect(within(round).getAllByRole("listitem")).toHaveLength(teams);
    expect(within(round).getByText(/no earlier draft, so these come from how people/)).toBeTruthy();
    // The empty page's drawing and button are for a league with nothing to show.
    expect(screen.queryByText(/No past drafts to learn from/)).toBeNull();
    expect(screen.queryByRole("link", { name: "Practice against this league" })).toBeNull();
    const rows = screen.getAllByRole("article");
    expect(rows).toHaveLength(teams);
    expect(rows.every((row) => row.querySelector("details")?.open === false)).toBe(true);
    // What shows while shut: the summary, and the likeliest pick beside it.
    const shut = rows[0]?.querySelectorAll("summary.osc-row, .osc-top") ?? [];
    const closed = [...shut].map((part) => part.textContent).join(" ");
    expect(closed).toContain("Team 1");
    expect(closed).toContain("Bijan Robinson");
    expect(closed).toContain("46%");
    expect(within(rows[0]!).getAllByText("Likely picks")).toHaveLength(1);
  });

  it("opens the person's own row, only when this league's settings told their spot", async () => {
    const opened = async (settingsRead: boolean) => {
      const storage = memory();
      const source = { kind: "sleeper", id: LEAGUE } as const;
      saveSetup(storage, { ...DEFAULT_SETUP, source, slot: 3, settingsRead });
      render(
        <ScoutingApp serverUrl={SERVER} storage={storage} fetch={answering(200, forecast(12))} />,
      );
      const rows = await screen.findAllByRole("article");
      const names = rows
        .filter((row) => row.querySelector("details")?.open)
        .map((row) => within(row).getByRole("heading", { level: 2 }).textContent);
      cleanup();
      return names;
    };
    expect(await opened(true)).toEqual(["Team 3 (you)"]);
    expect(await opened(false)).toEqual([]);
  });

  it("says a failed read is one, over the forecast too", async () => {
    open("sleeper", forecast(12, { notes: ["Past seasons could not be read (Timeout)."] }));
    const round = await screen.findByRole("region", { name: /^Round 1/ });
    expect(round.textContent).toContain("Past drafts couldn't be read just now");
    expect(round.textContent).not.toMatch(/no earlier draft/);
  });

  it("gives a row with nothing behind it nothing to open", async () => {
    const report = forecast(12);
    const [first, ...rest] = report.leaguemates;
    open("sleeper", { ...report, leaguemates: [{ ...first!, earlyPicks: [] }, ...rest] });
    const row = await screen.findByRole("article", { name: "Team 1" });
    expect(row.querySelector("details")).toBeNull();
    expect(within(row).getByText("No past drafts here")).toBeTruthy();
  });

  it("lists Team 2 before Team 10", async () => {
    const names = Array.from({ length: 12 }, (_, i) => `Team ${i + 1}`);
    const report = newLeague([...names].sort());
    open("espn", {
      ...report,
      leaguemates: report.leaguemates.map((m) =>
        m.teamName === "Team 3" ? { ...m, seasons: 1 } : m,
      ),
    });
    await screen.findAllByRole("article");
    // Down the first column, then down the second.
    expect(
      screen.getAllByRole("article").map((row) => row.querySelector("h2")?.textContent),
    ).toEqual(names);
  });
});

describe("the draft spots of a season that is over", () => {
  const words = "Numbered by last season's draft spots.";
  it.each([
    [2026, "2027-07-01", true],
    [2027, "2027-07-01", false],
    [null, "2027-07-01", false],
  ])("says whose they are: season %s on %s", (season, today, said) => {
    render(<Report report={{ ...REPORT, season }} now={Date.parse(today)} />);
    expect(screen.queryByText(words) !== null).toBe(said);
  });
});

describe("a past draft that can't be used (#1637)", () => {
  const newLeague = (more: Partial<ScoutingReport>): ScoutingReport => ({
    ...REPORT,
    platform: "espn",
    seasonsRead: [],
    leaguemates: REPORT.leaguemates.map((mate) => ({ ...mate, seasons: 0, earlyPicks: [] })),
    ...more,
  });
  const show = (report: ScoutingReport) =>
    render(
      <ScoutingApp
        serverUrl={SERVER}
        storage={chosen({ kind: "espn", id: LEAGUE })}
        fetch={answering(200, report)}
      />,
    );

  it("says why when it was the only one", async () => {
    for (const [why, words] of [
      ["auction", "it was an auction"],
      ["incomplete", "some of its picks are missing"],
    ] as const) {
      const unused = [{ season: "2026", why }];
      show(newLeague({ unused }));
      expect(
        await screen.findByText(`We read the 2026 draft, but it can't be used: ${words}.`),
      ).toBeTruthy();
      expect(screen.queryByText(/once this league has an earlier draft/)).toBeNull();
      cleanup();
    }
  });

  it("says why beside a season that could be", async () => {
    show({ ...REPORT, platform: "espn", unused: [{ season: "2023", why: "auction" }] });
    expect(
      await screen.findByText("We read the 2023 draft, but it can't be used: it was an auction."),
    ).toBeTruthy();
    expect(screen.getByText(/past season/)).toBeTruthy();
  });
});

describe("a league without past drafts", () => {
  const none: ScoutingReport = {
    ...REPORT,
    seasonsRead: [],
    openPicks: [],
    leaguemates: REPORT.leaguemates.map((m) => ({ ...m, seasons: 0, habits: [], earlyPicks: [] })),
  };
  /** The page, where the person wrote a note about these managers. */
  function open(noted: readonly string[]) {
    const notes = noted.map((managerId) => ({
      managerId,
      name: "Someone",
      marks: [],
      note: "Waits on quarterbacks",
    }));
    const fetchFn: LeagueFetch = (url) =>
      Promise.resolve({
        status: 200,
        json: () => Promise.resolve(url.includes("/mate-notes/") ? { notes, questions: [] } : none),
      });
    const asked = vi.fn(fetchFn);
    render(
      <ScoutingApp
        serverUrl={SERVER}
        storage={chosen({ kind: "sleeper", id: LEAGUE })}
        fetch={asked}
      />,
    );
    return asked;
  }

  it("says so once, with no row that says it again", async () => {
    const asked = open([]);
    await screen.findByText("No past drafts to learn from yet");
    await waitFor(() =>
      expect(asked.mock.calls.some(([url]) => url.includes("/mate-notes/"))).toBe(true),
    );
    await new Promise((done) => setTimeout(done, 0));
    expect(screen.queryAllByRole("article")).toHaveLength(0);
    expect(screen.queryByText("No past drafts here")).toBeNull();
  });

  it("keeps the row of somebody with a note", async () => {
    const one = none.leaguemates[1];
    open([one?.managerId ?? ""]);
    expect(await screen.findByRole("article", { name: one?.teamName ?? "" })).toBeTruthy();
    expect(screen.getAllByRole("article")).toHaveLength(1);
  });
});
