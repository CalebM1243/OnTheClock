import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ScoutingReport } from "../src/core/api.gen";
import type { LeagueFetch } from "../src/league/load";
import { saveChoice } from "../src/league/load";
import { loadScouting, looksLikeReport, shareText } from "../src/scouting/load";
import {
  likelyText,
  pickLabel,
  rememberedLeague,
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
    expect(odd.kind === "problem" && odd.message).toMatch(/doesn't understand/);
    const thrown = vi.fn(() => Promise.reject(new Error("offline")));
    const gone = await loadScouting(thrown, SERVER, "k", LEAGUE);
    expect(gone.kind === "problem" && gone.message).toMatch(/Couldn't reach/);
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

describe("ScoutingApp", () => {
  it("starts from the league picked on the waiver page and shows each leaguemate", async () => {
    const storage = memory();
    saveChoice(storage, { leagueId: LEAGUE, username: "someone" });
    expect(rememberedLeague(storage)).toBe(LEAGUE);
    const fetchFn = answering(200, REPORT);
    render(<ScoutingApp serverUrl={SERVER} storage={storage} fetch={fetchFn} />);
    const card = await screen.findByRole("article", { name: "Gridiron Gang" });
    expect(within(card).getByText("2 seasons: medium confidence")).toBeTruthy();
    expect(within(card).getByText(/Takes a kicker earlier than the league/)).toBeTruthy();
    expect(within(card).getByText(/No pattern/)).toBeTruthy();
    const table = within(card).getByRole("table", { name: "Likely picks, rounds 1-2" });
    expect(within(table).getByRole("rowheader", { name: "1.01" })).toBeTruthy();
    expect(within(table).getByRole("rowheader", { name: "2.12" })).toBeTruthy();
    // A manager with no history says so, and shows no habits.
    const newcomer = screen.getByRole("article", { name: "Sunday Funday" });
    expect(within(newcomer).getByText("No past drafts in this league")).toBeTruthy();
    expect(within(newcomer).queryByRole("list")).toBeNull();
    expect(screen.getAllByRole("article")).toHaveLength(12);
  });

  it("scouts a pasted league link and remembers it", async () => {
    const storage = memory();
    const fetchFn = answering(200, REPORT);
    render(<ScoutingApp serverUrl={SERVER} storage={storage} fetch={fetchFn} />);
    expect(fetchFn).not.toHaveBeenCalled();
    const input = screen.getByLabelText("Sleeper league link or ID");
    fireEvent.input(input, { target: { value: "not a league" } });
    fireEvent.click(screen.getByRole("button", { name: "Scout the league" }));
    expect(screen.getByRole("alert").textContent).toMatch(/Paste a Sleeper league/);
    fireEvent.input(input, { target: { value: `https://sleeper.com/leagues/${LEAGUE}/team` } });
    fireEvent.click(screen.getByRole("button", { name: "Scout the league" }));
    await screen.findByRole("heading", { name: "Before the draft" });
    expect(rememberedLeague(storage)).toBe(LEAGUE);
  });

  it("asks for a key and retries with it", async () => {
    const storage = memory({ "ontheclock.scouting.v1": LEAGUE });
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
    await screen.findByRole("heading", { name: "Before the draft" });
  });

  it("shows a problem with a way to try again", async () => {
    const storage = memory({ "ontheclock.scouting.v1": LEAGUE });
    const fetchFn = answering(503, {});
    render(<ScoutingApp serverUrl={SERVER} storage={storage} fetch={fetchFn} />);
    await screen.findByRole("alert");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(fetchFn).toHaveBeenCalledTimes(2));
  });

  it("lists the report's notes", async () => {
    const storage = memory({ "ontheclock.scouting.v1": LEAGUE });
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

describe("ESPN leagues", () => {
  const ESPN = "123456";
  const KEPT = [
    { leagueId: "999", season: 2026, readAt: "2026-12-15T00:00:00Z" },
    { leagueId: ESPN, season: 2026, readAt: "2026-12-15T00:00:00Z" },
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

  it("reads the report the extension sent for the league picked on the League page", async () => {
    const storage = memory({
      "ontheclock.league.platform.v1": "espn",
      "ontheclock.league.espn.v1": ESPN,
    });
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
    await screen.findByRole("heading", { name: "Before the draft" });
    expect(
      screen.getByText(/Sent by the extension from the ESPN league page \(3 h old\)/),
    ).toBeTruthy();
    const urls = fetchFn.mock.calls.map((call) => call[0]);
    expect(urls).toContain(`${SERVER}/api/v1/espn/leagues/${ESPN}/scouting`);
    // No Sleeper form on the ESPN side; the other league can be picked.
    expect(screen.queryByLabelText("Sleeper league link or ID")).toBeNull();
    fireEvent.change(screen.getByLabelText("ESPN league"), { target: { value: "999" } });
    await waitFor(() =>
      expect(fetchFn.mock.calls.map((call) => call[0])).toContain(
        `${SERVER}/api/v1/espn/leagues/999/scouting`,
      ),
    );
    expect(storage.getItem("ontheclock.league.espn.v1")).toBe("999");
  });

  it("says how to send a league when none was sent, or when its drafts weren't", async () => {
    const storage = memory({ "ontheclock.league.platform.v1": "espn" });
    const none = server(() => ({ status: 404, body: {} }), []);
    render(<ScoutingApp serverUrl={SERVER} storage={storage} fetch={none as LeagueFetch} />);
    expect(await screen.findByText(/No ESPN league yet/)).toBeTruthy();
    cleanup();
    const missing = server(() => ({ status: 404, body: {} }), KEPT.slice(0, 1));
    render(<ScoutingApp serverUrl={SERVER} storage={storage} fetch={missing as LeagueFetch} />);
    expect((await screen.findByRole("alert")).textContent).toMatch(
      /No ESPN read of this league's past drafts yet/,
    );
  });

  it("switches platform and remembers it", async () => {
    const storage = memory();
    const fetchFn = server(() => ({ status: 404, body: {} }), []);
    render(<ScoutingApp serverUrl={SERVER} storage={storage} fetch={fetchFn as LeagueFetch} />);
    expect(screen.getByLabelText("Sleeper league link or ID")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "ESPN" }));
    expect(await screen.findByText(/No ESPN league yet/)).toBeTruthy();
    expect(storage.getItem("ontheclock.league.platform.v1")).toBe("espn");
  });

  it("asks for a key before listing ESPN leagues", async () => {
    const storage = memory({ "ontheclock.league.platform.v1": "espn" });
    render(<ScoutingApp serverUrl={SERVER} storage={storage} fetch={answering(401, {})} />);
    expect(await screen.findByLabelText("Access key")).toBeTruthy();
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
      message: "The server is unavailable. Try again soon.",
    });
  });
});
