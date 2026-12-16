import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { SeasonDraftPick, SeasonDraftReport } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { loadDraftReport, looksLikeDraft, NO_DRAFT } from "../src/league/draft-load";
import {
  DraftVsReality,
  PickScatter,
  ReportView,
  TeamBars,
  barLayout,
  NAME_ROOM,
  pickText,
  shortName,
  recapDraft,
  signed,
  teamName,
} from "../src/league/DraftVsReality";
import { textEms } from "../src/league/bar-names";
import { LeagueApp } from "../src/league/LeagueApp";
import { saveChoice, type LeagueFetch } from "../src/league/load";

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const LEAGUE = "1180208371531350016";
const BASE = "https://example.test";

function pick(over: Partial<SeasonDraftPick>): SeasonDraftPick {
  return {
    pickNo: 1,
    slot: 1,
    round: 1,
    team: 1,
    name: "Star Back",
    position: "RB",
    amount: null,
    keeper: false,
    value: 120,
    expected: 80,
    over: 40,
    ...over,
  };
}

const STAR = pick({});
const BUST = pick({
  pickNo: 14,
  slot: 14,
  round: 2,
  team: 2,
  name: "Cold Receiver",
  position: "WR",
  value: 0,
  expected: 60,
  over: -60,
});

const REPORT: SeasonDraftReport = {
  kind: "snake",
  teams: 2,
  weeksGraded: 14,
  readAt: null,
  teamNames: {},
  picks: [STAR, BUST, pick({ pickNo: 3, slot: 3, name: "Kept Guy", keeper: true, over: 0 })],
  curve: [
    { slot: 1, expected: 80 },
    { slot: 2, expected: 70 },
    { slot: 3, expected: 60 },
  ],
  teamDrafts: [
    { team: 1, picks: 2, value: 200, over: 40, grade: "A", rank: 1, best: STAR, worst: STAR },
    { team: 2, picks: 2, value: 30, over: -60, grade: "D", rank: 2, best: BUST, worst: BUST },
  ],
  steals: [STAR],
  busts: [BUST],
  roundBests: [{ round: 1, best: STAR }],
};

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function answer(status: number, body: unknown = {}) {
  return { status, json: () => Promise.resolve(body) };
}

describe("draft vs reality loading", () => {
  it("asks the right route for each platform, with the key", async () => {
    const urls: string[] = [];
    const fetch: LeagueFetch = (url, init) => {
      urls.push(`${url} ${init.headers.Authorization}`);
      return Promise.resolve(answer(200, REPORT));
    };
    expect((await loadDraftReport(fetch, BASE, TOKEN, "sleeper", LEAGUE)).kind).toBe("ok");
    expect((await loadDraftReport(fetch, BASE, TOKEN, "espn", "555")).kind).toBe("ok");
    expect(urls).toEqual([
      `${BASE}/api/v1/sleeper/leagues/${LEAGUE}/draft-report Bearer ${TOKEN}`,
      `${BASE}/api/v1/espn/leagues/555/draft-report Bearer ${TOKEN}`,
    ]);
  });

  it("explains each way it can fail", async () => {
    const give =
      (status: number, body: unknown = {}): LeagueFetch =>
      () =>
        Promise.resolve(answer(status, body));
    const read = (status: number, body?: unknown) =>
      loadDraftReport(give(status, body), BASE, TOKEN, "sleeper", LEAGUE);
    expect(await read(401)).toMatchObject({ kind: "needs-key" });
    expect(await read(409)).toEqual({ kind: "problem", message: NO_DRAFT });
    expect(await read(404)).toMatchObject({ kind: "problem" });
    expect(await read(200, { picks: 1 })).toMatchObject({ kind: "problem" });
    const espn = await loadDraftReport(give(404), BASE, TOKEN, "espn", "555");
    expect((espn as { message: string }).message).toContain("built the extension yourself");
    const offline: LeagueFetch = () => Promise.reject(new Error("offline"));
    expect(await loadDraftReport(offline, BASE, TOKEN, "sleeper", LEAGUE)).toMatchObject({
      kind: "problem",
    });
    expect(looksLikeDraft(REPORT)).toBe(true);
    expect(looksLikeDraft(null)).toBe(false);
  });
});

describe("draft vs reality page", () => {
  it("words picks, teams and points", () => {
    expect(signed(3)).toBe("+3.0");
    expect(signed(-3)).toBe("-3.0");
    expect(signed(0)).toBe("0.0");
    expect(teamName({ "3": "Little Lambs" }, 3)).toBe("Little Lambs");
    expect(teamName({}, 3)).toBe("Team 3");
    expect(teamName(undefined, 3)).toBe("Team 3");
    expect(pickText(STAR, false)).toBe("Star Back (RB), pick 1");
    expect(pickText(pick({ amount: 42, position: null }), true)).toBe("Star Back, $42");
    expect(pickText(pick({ amount: null }), true)).toBe("Star Back (RB), pick 1");
  });

  it("shows grades, steals, busts and the best of each round", async () => {
    const fetch: LeagueFetch = () => Promise.resolve(answer(200, REPORT));
    render(
      <DraftVsReality
        serverUrl={BASE}
        fetch={fetch}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        onKey={() => undefined}
      />,
    );
    expect(await screen.findByText("Draft grades in hindsight")).toBeTruthy();
    expect(screen.getByText("A")).toBeTruthy();
    expect(screen.getByText("D")).toBeTruthy();
    expect(screen.getAllByText("+40.0").length).toBeGreaterThan(0);
    expect(screen.getAllByText("-60.0").length).toBeGreaterThan(0);
    expect(screen.getByText("Biggest steals")).toBeTruthy();
    expect(screen.getByText("Biggest busts")).toBeTruthy();
    expect(screen.getByText(/Round 1: Star Back \(RB\), pick 1/)).toBeTruthy();
    expect(screen.getByText(/Graded on 14 played weeks/)).toBeTruthy();
  });

  it("labels an auction by price", () => {
    const priced = {
      ...REPORT,
      kind: "auction" as const,
      steals: [pick({ amount: 12 })],
      roundBests: [{ round: 1, best: pick({ amount: 12 }) }],
    };
    render(<ReportView report={priced} names={{ "1": "Little Lambs" }} />);
    expect(screen.getByText("Best value by price tier")).toBeTruthy();
    expect(screen.getByText(/Tier 1: Star Back \(RB\), \$12/)).toBeTruthy();
    expect(screen.getAllByText(/Little Lambs/).length).toBeGreaterThan(0);
  });

  it("says plainly when there are no steals or busts", () => {
    render(<ReportView report={{ ...REPORT, steals: [], busts: [] }} names={undefined} />);
    expect(screen.getByText("No steals yet.")).toBeTruthy();
    expect(screen.getByText("No busts yet.")).toBeTruthy();
  });

  it("draws the charts with a text alternative", () => {
    const { container } = render(
      <>
        <TeamBars teams={REPORT.teamDrafts} names={undefined} />
        <PickScatter report={REPORT} />
      </>,
    );
    const charts = container.querySelectorAll("svg[role='img']");
    expect(charts).toHaveLength(2);
    expect(charts[0]?.getAttribute("aria-label")).toContain("Team 1 +40.0");
    expect(charts[1]?.getAttribute("aria-label")).toContain("3 picks");
    expect(container.querySelectorAll("circle")).toHaveLength(3);
    expect(container.querySelector(".otv-dot-good")).toBeTruthy();
    expect(container.querySelector(".otv-dot-bad")).toBeTruthy();
    expect(container.querySelector(".otv-keeper")).toBeTruthy();
    expect(container.querySelector("path")?.getAttribute("d")).toMatch(/^M/);
  });

  it("draws nothing when there is nothing", () => {
    const { container } = render(
      <>
        <TeamBars teams={[]} names={undefined} />
        <PickScatter report={{ ...REPORT, picks: [] }} />
      </>,
    );
    expect(container.querySelector("svg")).toBeNull();
  });

  it("asks for a key, or offers another try", async () => {
    const give =
      (status: number): LeagueFetch =>
      () =>
        Promise.resolve(answer(status));
    const view = (fetch: LeagueFetch) =>
      render(
        <DraftVsReality
          serverUrl={BASE}
          fetch={fetch}
          token={TOKEN}
          platform="espn"
          leagueId="555"
          onKey={() => undefined}
        />,
      );
    view(give(401));
    expect(await screen.findByText(/Enter your access key/)).toBeTruthy();
    cleanup();
    let calls = 0;
    view(() => {
      calls += 1;
      return Promise.resolve(answer(500));
    });
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    await waitFor(() => expect(calls).toBe(2));
  });

  it("is a tab of the league page, using the league picked on the waivers tab", async () => {
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "someone" });
    const urls: string[] = [];
    const fetch: LeagueFetch = (url) => {
      urls.push(url);
      return Promise.resolve(answer(200, REPORT));
    };
    render(<LeagueApp serverUrl={BASE} storage={store} fetch={fetch} now={() => 0} />);
    fireEvent.click(screen.getByRole("button", { name: "Draft vs reality" }));
    expect(await screen.findByText("Draft grades in hindsight")).toBeTruthy();
    expect(urls.some((u) => u.endsWith(`/sleeper/leagues/${LEAGUE}/draft-report`))).toBe(true);
  });

  it("feeds the season recap's draft awards, keepers left out", () => {
    const named = { ...REPORT, teamNames: { "2": "Little Lambs" } };
    expect(recapDraft(named)).toEqual([
      { team: "Team 1", player: "Star Back", round: 1, surplus: 40 },
      { team: "Little Lambs", player: "Cold Receiver", round: 2, surplus: -60 },
    ]);
  });

  it("puts the draft steal and bust on the season recap", async () => {
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "someone" });
    const card = { moves: [], teams: [], weeksGraded: 9, readAt: null, teamNames: {} };
    const fetch: LeagueFetch = (url) =>
      Promise.resolve(answer(200, url.endsWith("/draft-report") ? REPORT : card));
    render(<LeagueApp serverUrl={BASE} storage={store} fetch={fetch} now={() => 0} />);
    fireEvent.click(screen.getByRole("button", { name: "Season recap" }));
    expect(await screen.findByText("Draft steal")).toBeTruthy();
    expect(screen.getByText("Draft bust")).toBeTruthy();
  });

  it("keeps the longest bars' labels clear of the names and inside the chart", () => {
    // A label is at most 7 characters ("-1264.2"); at 12 px each is under 7.5 px wide.
    const widest = 7 * 7.5;
    for (const over of [-264.2, -1264.2, -0.4]) {
      const bar = barLayout(over, Math.abs(over));
      expect(bar.anchor).toBe("end");
      expect(bar.labelX - widest).toBeGreaterThanOrEqual(NAME_ROOM);
      expect(bar.x).toBeGreaterThan(NAME_ROOM);
    }
    for (const over of [401.6, 1264.2]) {
      const bar = barLayout(over, over);
      expect(bar.labelX + widest).toBeLessThanOrEqual(640);
    }
    const small = barLayout(10, 264.2);
    expect(small.width).toBeGreaterThan(1);
    expect(barLayout(0, 0).width).toBe(1);
  });

  it("shortens long team names by their width, keeping the full one in a tooltip", () => {
    expect(shortName("Team 3")).toBe("Team 3");
    for (const name of [
      "Bench Warmers Anonymous",
      "Dynasty Dreamers Who Never Wake Up",
      "WWWWWWWWWWWWWWWWWWWWWWWWWWWWW",
      "MMMMMMMMMMMMMMM",
      "illlllllllllllllllllllllllllllllllllllll",
    ]) {
      const cut = shortName(name);
      expect(textEms(cut) * 13).toBeLessThanOrEqual(NAME_ROOM - 10);
      expect(cut.endsWith("…")).toBe(true);
      expect(name.startsWith(cut.slice(0, -1))).toBe(true);
    }
    expect(shortName("Bench Warmers").endsWith("…")).toBe(false);
    expect(shortName("A very long team name indeed, really")).not.toMatch(/ …$/);
    const { container } = render(
      <TeamBars
        teams={REPORT.teamDrafts}
        names={{ "1": "A very long team name indeed, really" }}
      />,
    );
    expect(container.querySelector(".otv-label title")?.textContent).toBe(
      "A very long team name indeed, really",
    );
  });
});
