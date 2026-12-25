import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { MarketView, ServedReport } from "../src/core/api.gen";
import { encodeHello, parseMessage, type ReportMessage } from "../src/core/messages";
import { GENEROUS, reportView, seasonNote, slotLabel } from "../src/core/report-view";
import { reduce, type DraftState } from "../src/core/state";
import { buildView } from "../src/core/view";
import { demoDraftReport, demoMessages } from "../src/demo/scenario";
import { Panel } from "../src/ui/Panel";
import { NOW, demo, demoState } from "./helpers";

afterEach(() => {
  cleanup();
  Reflect.deleteProperty(navigator, "clipboard");
});

function clipboardIs(clipboard: { writeText: (text: string) => Promise<void> }): void {
  Object.defineProperty(navigator, "clipboard", { value: clipboard, configurable: true });
}

/** The demo draft, over: the last board says so. */
function finished(): DraftState {
  const [live] = demoMessages(demo());
  const snapshot = { ...live.snapshot, status: "complete" as const, onTheClock: null };
  return reduce(demoState(), {
    kind: "message",
    message: { ...live, feed: "finished", snapshot },
  });
}

function withReport(state: DraftState = finished(), message: ReportMessage = demoDraftReport()) {
  return reduce(state, { kind: "message", message });
}

function show(state: DraftState, slot: number | null = 7) {
  const onChooseSlot = vi.fn();
  const onRetry = vi.fn();
  const result = render(
    <Panel view={buildView(state, slot, NOW)} onChooseSlot={onChooseSlot} onRetry={onRetry} />,
  );
  return {
    ...result,
    rerenderWith: (next: DraftState) =>
      result.rerender(
        <Panel view={buildView(next, slot, NOW)} onChooseSlot={onChooseSlot} onRetry={onRetry} />,
      ),
  };
}

describe("report messages", () => {
  it("reads the server's report and its refusal", () => {
    const message = demoDraftReport();
    expect(parseMessage(JSON.stringify(message))).toEqual({ ok: true, message });
    expect(parseMessage('{"type":"reportUnavailable","detail":"an auction"}')).toEqual({
      ok: true,
      message: { type: "reportUnavailable", detail: "an auction" },
    });
  });

  it("refuses a report that is not the right shape", () => {
    const wrongs: ((copy: any) => void)[] = [
      (copy) => (copy.report.teams = "twelve"),
      (copy) => (copy.report.teams[0].grade = 3),
      (copy) => (copy.report.teams[0].lineup[0].points = "lots"),
      (copy) => (copy.report.teams[0].market.unit = "euros"),
      (copy) => (copy.report.teams[0].market.bestValue.playerName = null),
      (copy) => delete copy.report.seasons,
    ];
    for (const wrong of wrongs) {
      const copy = structuredClone(demoDraftReport());
      wrong(copy);
      expect(parseMessage(JSON.stringify(copy)).ok).toBe(false);
    }
  });

  it("asks for the report in the hello only when told to", () => {
    expect(encodeHello({ token: "t", report: true })).toBe('{"token":"t","report":true}');
    expect(encodeHello({ token: "t", report: false })).toBe('{"token":"t"}');
  });
});

describe("the report in the state", () => {
  it("keeps the report, and a later refusal does not wipe it", () => {
    const state = withReport();
    expect(state.draftReport?.report.teams).toHaveLength(12);
    expect(state.draftReport).not.toHaveProperty("type");
    const refused = reduce(state, {
      kind: "message",
      message: { type: "reportUnavailable", detail: "busy" },
    });
    expect(refused).toBe(state);
    const none = reduce(finished(), {
      kind: "message",
      message: { type: "reportUnavailable", detail: "an auction" },
    });
    expect(none.noDraftReport).toBe("an auction");
  });
});

describe("reportView", () => {
  it("leaves defender spots out of the grade's rows, and says so once", () => {
    const message = structuredClone(demoDraftReport()) as unknown as {
      report: {
        teams: {
          slot: number;
          strengths: string[];
          lineup: { slot: string; label: string; playerName: string | null }[];
        }[];
      };
    };
    const team = message.report.teams.find((one) => one.slot === 7)!;
    const rows = team.lineup.length;
    const spot = team.lineup[0]!;
    team.lineup.push({ ...spot, slot: "DL", label: "DL1", playerName: null });
    team.lineup.push({ ...spot, slot: "IDP_FLEX", label: "IDP", playerName: null });
    team.strengths.push("DL1");
    const state = withReport(finished(), message as unknown as ReportMessage);
    const mine = reportView(state, 7)!.mine!;
    expect(mine.lineup).toHaveLength(rows);
    expect(mine.strengths).not.toContain("DL1");
    expect(mine.missing).toBe("Your 2 defenders aren't rated and don't count in this grade.");
  });

  it("is absent while the draft is on, and waits once it is over", () => {
    expect(reportView(demoState(), 7)).toBeNull();
    expect(reportView(finished(), 7)).toMatchObject({ status: "waiting", rows: [] });
    const none = reduce(finished(), {
      kind: "message",
      message: { type: "reportUnavailable", detail: "the draft has no teams" },
    });
    expect(reportView(none, 7)).toMatchObject({
      status: "none",
      message: "No draft report: the draft has no teams.",
    });
  });

  it("puts the person's team in the headline and the ranking in the share text", () => {
    const view = reportView(withReport(), 7);
    expect(view?.status).toBe("ready");
    expect(view?.rows.map((row) => row.rank)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]);
    expect(view?.mine?.rank).toBe(1);
    expect(view?.headline).toBe("1st of 12 in the power ranking");
    const lines = view?.shareText.split("\n") ?? [];
    expect(lines[0]).toBe("Draft report (Handcuff)");
    expect(lines).toHaveLength(13);
    expect(lines[1]).toMatch(
      /^1\. .+: A \(wins 57% of weekly matchups, playoffs 80%, title 18%\)$/,
    );
    expect(view?.caveat).toBe(GENEROUS);
    expect(GENEROUS).toMatch(/74-89%.*about 13% of all teams.*62-68%.*51-52%.*in 2025.*in 2026/);
    // No team chosen: no headline or caveat, every row still there.
    expect(reportView(withReport(), null)).toMatchObject({
      mine: null,
      headline: null,
      caveat: null,
    });
  });

  it("words slots, market gains and auction prices plainly", () => {
    expect(slotLabel("RB", "RB2")).toBe("RB2");
    expect(slotLabel("FLEX", "FLEX")).toBe("Flex");
    expect(slotLabel("FLEX", "FLEX2")).toBe("Flex 2");
    expect(slotLabel("SUPER_FLEX", "SUPER_FLEX")).toBe("Superflex");
    expect(slotLabel("BN", "BENCH")).toBe("Bench depth");

    const message = demoDraftReport();
    const team = message.report.teams[0]!;
    const dollars: MarketView = {
      unit: "dollars",
      gain: -12.4,
      leagueRank: 9,
      bestValue: {
        playerName: "A Player",
        position: "WR",
        pickNo: null,
        adp: 40,
        paid: 8,
        expectedPrice: 14.6,
        gain: 6.6,
      },
      biggestReach: null,
    };
    const auction: ReportMessage = {
      ...message,
      report: {
        ...message.report,
        draftType: "auction",
        playoffTeams: null,
        teams: [
          { ...team, market: dollars, playoffs: null, title: null, withoutProjection: ["X"] },
        ],
      },
    };
    const row = reportView(withReport(finished(), auction), team.slot)?.mine;
    expect(row?.market).toBe("$12 over the market's prices (9th of 1)");
    expect(row?.bestValue).toBe("Best value: A Player: $8 paid, about $15 expected");
    expect(row?.reach).toBeNull();
    expect(row?.missing).toBe("No projection for X: counted as waiver pickups.");
    const view = reportView(withReport(finished(), auction), team.slot);
    expect(view?.headline).toBe("1st of 1 in the power ranking");
    expect(view?.notes.some((note) => note.startsWith("Assumes"))).toBe(false);
  });

  it("says whose season the odds come from, in words", () => {
    const report = demoDraftReport().report;
    expect(seasonNote(report)).toBe(
      "Uses your league's season: 14 regular-season weeks and 6 playoff teams.",
    );
    expect(seasonNote({ ...report, roundWeeks: [1, 1, 2], reseed: true, medianGame: true })).toBe(
      "Uses your league's season: 14 regular-season weeks and 6 playoff teams, a two-week final, re-seeded after each round, a game against the league median every week.",
    );
    expect(seasonNote({ ...report, playoffTeams: 4, roundWeeks: [2, 2] })).toBe(
      "Uses your league's season: 14 regular-season weeks and 4 playoff teams, two-week playoff rounds.",
    );
    expect(seasonNote({ ...report, roundWeeks: [2, 1, 1] })).toMatch(
      /, playoff rounds of 2, 1, 1 weeks\.$/,
    );
    const assumed =
      "Assumes 14 regular-season weeks and 6 playoff teams, one week a round (no playoff settings from the league).";
    expect(seasonNote({ ...report, leagueSettings: false })).toBe(assumed);
    // A server from before league settings were read sends none of the new fields.
    const { leagueSettings, roundWeeks, reseed, medianGame, divisions, ...older } = report;
    expect([leagueSettings, roundWeeks, reseed, medianGame, divisions]).toEqual([
      true,
      [],
      false,
      false,
      0,
    ]);
    const fromOlder = parseMessage(JSON.stringify({ ...demoDraftReport(), report: older }));
    expect(fromOlder.ok).toBe(true);
    expect(seasonNote(older as typeof report)).toBe(assumed);
    // Too few teams for the common playoffs, and none of its own: nothing to say.
    expect(seasonNote({ ...report, playoffTeams: null, leagueSettings: false })).toBeNull();
    const view = reportView(withReport(), 7);
    expect(view?.notes).toContain(seasonNote(report));
  });

  it("says when division winners take the top seeds", () => {
    const report = demoDraftReport().report;
    expect(seasonNote({ ...report, divisions: 2 })).toBe(
      "Uses your league's season: 14 regular-season weeks and 6 playoff teams, division winners seeded first.",
    );
    expect(seasonNote({ ...report, divisions: 3, medianGame: true })).toBe(
      "Uses your league's season: 14 regular-season weeks and 6 playoff teams, a game against the league median every week, division winners seeded first.",
    );
    expect(seasonNote({ ...report, leagueSettings: false, divisions: 2 })).toBe(
      "Assumes 14 regular-season weeks and 6 playoff teams, one week a round, division winners seeded first (no playoff settings from the league).",
    );
  });

  it("refuses season fields of the wrong shape", () => {
    const wrongs: ((copy: any) => void)[] = [
      (copy) => (copy.report.leagueSettings = "yes"),
      (copy) => (copy.report.reseed = 1),
      (copy) => (copy.report.medianGame = "no"),
      (copy) => (copy.report.roundWeeks = [1, "2"]),
      (copy) => (copy.report.roundWeeks = 2),
      (copy) => (copy.report.roundWeeks = [1, 1, 1, 1, 1, 1, 1, 1, 1]),
      (copy) => (copy.report.divisions = "two"),
      (copy) => (copy.report.divisions = -1),
    ];
    for (const wrong of wrongs) {
      const copy = structuredClone(demoDraftReport());
      wrong(copy);
      expect(parseMessage(JSON.stringify(copy)).ok).toBe(false);
    }
  });

  it("says when the projections stand in for a season that has none yet", () => {
    const message = demoDraftReport();
    const served: ServedReport = {
      ...message,
      projections: { ...message.projections, season: "2026", standsInFor: "2027" },
    };
    const view = reportView(withReport(finished(), { ...served, type: "report" }), 7);
    expect(view?.notes).toContain("There are no 2027 projections yet, so this uses 2026's.");
    const unread = { ...served, projections: { ...served.projections, unread: true } };
    expect(reportView(withReport(finished(), { ...unread, type: "report" }), 7)?.notes).toContain(
      "The 2027 projections could not be read, so this uses 2026's for now.",
    );
  });
});

describe("the report tab", () => {
  it("opens by itself once the report comes, and shows the person's team first", () => {
    const { rerenderWith } = show(finished());
    expect(screen.getByRole("tab", { name: "Report" }).getAttribute("aria-selected")).toBe("true");
    expect(screen.getByText("The draft is over. Working out the draft report…")).toBeTruthy();
    rerenderWith(withReport());
    const mine = screen.getByRole("region", { name: "Your team" });
    expect(within(mine).getByText("1st of 12 in the power ranking")).toBeTruthy();
    expect(within(mine).getByRole("table")).toBeTruthy();
    expect(within(mine).getByText(GENEROUS)).toBeTruthy();
    const ranking = screen.getByRole("region", { name: "Power ranking" });
    expect(within(ranking).getAllByRole("listitem")).toHaveLength(12);
  });

  it("leaves the person on another tab once they move off the report", () => {
    const { rerenderWith } = show(withReport());
    fireEvent.click(screen.getByRole("tab", { name: "Opponents" }));
    rerenderWith(withReport());
    expect(screen.getByRole("tab", { name: "Opponents" }).getAttribute("aria-selected")).toBe(
      "true",
    );
  });

  it("opens a team's details on a click, and says so to screen readers", () => {
    show(withReport());
    const ranking = screen.getByRole("region", { name: "Power ranking" });
    const button = within(ranking).getAllByRole("button")[1]!;
    expect(button.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(button);
    expect(button.getAttribute("aria-expanded")).toBe("true");
    const details = document.getElementById(button.getAttribute("aria-controls") ?? "");
    expect(details?.querySelector("table")).toBeTruthy();
    fireEvent.click(button);
    expect(button.getAttribute("aria-expanded")).toBe("false");
  });

  it("copies the ranking as text, and says when it can't", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    clipboardIs({ writeText });
    show(withReport());
    fireEvent.click(screen.getByRole("button", { name: "Copy as text" }));
    await waitFor(() => expect(screen.getByText("Copied the power ranking.")).toBeTruthy());
    expect(writeText).toHaveBeenCalledWith(reportView(withReport(), 7)?.shareText);

    cleanup();
    clipboardIs({ writeText: () => Promise.reject(new Error("no")) });
    show(withReport());
    fireEvent.click(screen.getByRole("button", { name: "Copy as text" }));
    await waitFor(() =>
      expect(screen.getByText("Couldn't copy: the browser said no.")).toBeTruthy(),
    );
  });

  it("shows names as text, whatever they contain", () => {
    const message = demoDraftReport();
    const evil = "<img src=x onerror=alert(1)>";
    const [first, ...rest] = message.report.teams;
    const teams = [{ ...first!, name: evil }, ...rest];
    show(withReport(finished(), { ...message, report: { ...message.report, teams } }));
    expect(screen.getAllByText(evil).length).toBeGreaterThan(0);
    expect(document.querySelector("img")).toBeNull();
  });
});
