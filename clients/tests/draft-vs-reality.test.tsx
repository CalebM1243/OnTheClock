import { PlayerOpener } from "../src/player/Tap";
import { openTab } from "./more-tabs";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { SeasonDraftPick, SeasonDraftReport } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { loadDraftReport, looksLikeDraft, NO_DRAFT } from "../src/league/draft-load";
import {
  DraftVsReality,
  PickScatter,
  ReportView,
  pickText,
  recapDraft,
  signed,
  teamName,
} from "../src/league/DraftVsReality";
import { PicturesFrom } from "../src/league/pics";
import { LeagueApp } from "../src/league/LeagueApp";
import { saveChoice, type LeagueFetch } from "../src/league/load";
import { MovesPanel } from "../src/league/MovesPanel";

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
    expect((espn as { message: string }).message).toContain("Open your league on ESPN");
    expect((espn as { message: string }).message).not.toContain("npm");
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
    expect(pickText(STAR, false)).toBe("Star Back (RB), pick\u00a01");
    expect(pickText(pick({ amount: 42, position: null }), true)).toBe("Star Back, $42");
    expect(pickText(pick({ amount: null }), true)).toBe("Star Back (RB), pick\u00a01");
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
    expect(screen.queryByText(/points of lineup against/)).toBeNull();
    const rounds = screen.getByText("Best value by round").closest("details");
    expect(rounds?.open).toBe(false);
    expect(rounds?.querySelector("li")?.textContent).toMatch(
      /^Round 1.*Star Back Pick\u00a01 · Team 1/,
    );
    expect(screen.getByText(/Graded on 14 played weeks/)).toBeTruthy();
  });

  it("says '1 played week' after one week and '2 played weeks' after two", async () => {
    for (const [weeksGraded, text] of [
      [1, /Graded on 1 played week\./],
      [2, /Graded on 2 played weeks\./],
    ] as const) {
      const fetch: LeagueFetch = () => Promise.resolve(answer(200, { ...REPORT, weeksGraded }));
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
      expect(await screen.findByText(text)).toBeTruthy();
      cleanup();
    }
  });

  it("leads with your own grade, place and picks when your team is known", () => {
    const draft = REPORT.teamDrafts[1]!;
    const mine = {
      ...REPORT,
      myTeam: 2,
      teamDrafts: [REPORT.teamDrafts[0]!, { ...draft, worst: STAR }],
    };
    const { container } = render(<ReportView report={mine} names={undefined} />);
    const lead = screen
      .getByRole("heading", { name: "Draft grades in hindsight" })
      .closest("section") as HTMLElement;
    expect(lead.querySelector(".otv-yours-grade")?.textContent).toBe("D");
    expect(lead.querySelector(".otv-yours-sub")?.textContent).toContain("2nd of 2");
    expect(lead.querySelector(".otv-yours-sub")?.textContent).toContain("-60.0 pts");
    const picks = [...lead.querySelectorAll("li")].map((li) => li.textContent);
    expect(picks[0]).toMatch(/Cold Receiver.*your best/);
    expect(picks[1]).toMatch(/Star Back.*your worst/);
    expect(screen.getByRole("heading", { name: "Every team" })).toBeTruthy();
    expect(container.querySelectorAll("[data-page-heading]")).toHaveLength(1);
  });

  it("draws each of your own picks with his club's logo (issue #1930)", () => {
    const draft = REPORT.teamDrafts[1]!;
    const best = pick({ pickNo: 3, playerId: "101", club: "KC" });
    const worst = pick({ pickNo: 4, playerId: "102" });
    render(
      <PicturesFrom platform="espn">
        <ReportView
          report={{ ...REPORT, myTeam: 2, teamDrafts: [{ ...draft, best, worst }] }}
          names={undefined}
        />
      </PicturesFrom>,
    );
    const rows = [...document.querySelectorAll(".otv-yours li")];
    const logos = rows.map((li) =>
      [...li.querySelectorAll("img")].some((img) => img.src.includes("teamlogos/nfl/500/kc")),
    );
    expect(logos).toEqual([true, false]);
  });

  it("says one pick once, and leads with the list when your team is unknown or ungraded", () => {
    const { container, rerender } = render(
      <ReportView report={{ ...REPORT, myTeam: 2 }} names={undefined} />,
    );
    expect(container.querySelectorAll(".otv-yours li")).toHaveLength(1);
    const ungraded = REPORT.teamDrafts.map((t) => (t.team === 2 ? { ...t, grade: "" } : t));
    for (const report of [REPORT, { ...REPORT, myTeam: 2, teamDrafts: ungraded }]) {
      rerender(<ReportView report={report} names={undefined} />);
      expect(container.querySelector(".otv-yours")).toBeNull();
      expect(screen.queryByRole("heading", { name: "Every team" })).toBeNull();
      expect(container.querySelectorAll("[data-page-heading]")).toHaveLength(1);
    }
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
    const tier = screen.getByText("Best value by price tier").closest("details");
    expect(tier?.querySelector("li")?.textContent).toMatch(
      /^Tier 1.*Star Back \$12 · Little Lambs/,
    );
    expect(screen.getAllByText(/Little Lambs/).length).toBeGreaterThan(0);
  });

  it("says plainly when there are no steals or busts", () => {
    render(<ReportView report={{ ...REPORT, steals: [], busts: [] }} names={undefined} />);
    expect(screen.getByText("No steals yet.")).toBeTruthy();
    expect(screen.getByText("No busts yet.")).toBeTruthy();
  });

  it("shows three steals with their faces, then all of them", () => {
    const steals = Array.from({ length: 8 }, (_, i) =>
      pick({ pickNo: i + 1, name: `Player ${i + 1}`, playerId: `${100 + i}`, club: "KC" }),
    );
    render(
      <PicturesFrom platform="sleeper">
        <ReportView report={{ ...REPORT, steals }} names={undefined} />
      </PicturesFrom>,
    );
    const card = screen.getByText("Biggest steals").closest("section") as HTMLElement;
    expect(card.querySelectorAll("li")).toHaveLength(3);
    expect(card.querySelector("img")?.getAttribute("src")).toContain("100");
    expect(card.querySelector("li")?.textContent).toContain("120\u00a0pts, 80\u00a0usual");
    fireEvent.click(screen.getByRole("button", { name: "Show all 8 steals" }));
    expect(card.querySelectorAll("li")).toHaveLength(8);
  });

  it("draws letters, and no picture, for a kept report without ids", () => {
    render(
      <PicturesFrom platform="espn">
        <ReportView report={REPORT} names={undefined} />
      </PicturesFrom>,
    );
    const card = screen.getByText("Biggest steals").closest("section") as HTMLElement;
    expect(card.querySelector("img")).toBeNull();
    expect(card.querySelector("[data-letters='SB']")).not.toBeNull();
  });

  it("draws the charts with a text alternative", () => {
    const { container } = render(<PickScatter report={REPORT} />);
    const charts = container.querySelectorAll("svg[role='img']");
    expect(charts).toHaveLength(1);
    expect(charts[0]?.getAttribute("aria-label")).toContain("3 picks");
    expect(container.querySelectorAll("circle")).toHaveLength(3);
    expect(container.querySelector(".otv-dot-good")).toBeTruthy();
    expect(container.querySelector(".otv-dot-bad")).toBeTruthy();
    expect(container.querySelector(".otv-keeper")).toBeTruthy();
    expect(container.querySelector("path")?.getAttribute("d")).toMatch(/^M/);
  });

  it("draws nothing when there is nothing", () => {
    const { container } = render(<PickScatter report={{ ...REPORT, picks: [] }} />);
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

  it("asks for faces on the League page, from the league's own site", async () => {
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "someone" });
    const report = { ...REPORT, steals: [pick({ playerId: "4046" })] };
    const fetch: LeagueFetch = () => Promise.resolve(answer(200, report));
    const { container } = render(
      <LeagueApp serverUrl={BASE} storage={store} fetch={fetch} now={() => 0} />,
    );
    await openTab("Draft vs reality");
    await screen.findByText("Biggest steals");
    const faces = [...container.querySelectorAll("img")].map((img) => img.getAttribute("src"));
    expect(faces).toContain("https://sleepercdn.com/content/nfl/players/thumb/4046.jpg");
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
    await openTab("Draft vs reality");
    expect(await screen.findByText("Draft grades in hindsight")).toBeTruthy();
    expect(urls.some((u) => u.includes(`/sleeper/leagues/${LEAGUE}/draft-report?user=`))).toBe(
      true,
    );
  });

  it.each(["sleeper", "espn"] as const)(
    "draws your two picks' pictures on %s",
    async (platform) => {
      const store = new Store();
      if (platform === "sleeper") saveChoice(store, { leagueId: LEAGUE, username: "someone" });
      else store.setItem("ontheclock.league.espn.v1", "555");
      const best = pick({ playerId: "4046" });
      const worst = { ...BUST, team: 1, playerId: "4047" };
      const teamDrafts = [{ ...REPORT.teamDrafts[0]!, best, worst }];
      const fetch: LeagueFetch = (url) =>
        Promise.resolve(
          url.endsWith("/espn/leagues")
            ? answer(200, { leagues: [{ leagueId: "555", name: "Work" }] })
            : answer(200, { ...REPORT, myTeam: 1, teamDrafts }),
        );
      const panel = { serverUrl: BASE, fetch, token: TOKEN, storage: store, now: () => 0 };
      render(<MovesPanel {...panel} platform={platform} as="draft" onKey={() => undefined} />);
      await screen.findByText("Your draft");
      const faces = [...document.querySelectorAll<HTMLImageElement>(".otv-yours img")];
      expect(faces.map((img) => /404[67]/.exec(img.src)?.[0])).toEqual(["4046", "4047"]);
    },
  );

  it("feeds the season recap's draft awards, keepers left out", () => {
    const named = { ...REPORT, teamNames: { "2": "Little Lambs" } };
    expect(recapDraft(named)).toEqual([
      { team: "Team 1", teamNo: 1, player: "Star Back", round: 1, surplus: 40 },
      { team: "Little Lambs", teamNo: 2, player: "Cold Receiver", round: 2, surplus: -60 },
    ]);
  });

  it("puts the draft steal and bust on the season recap", async () => {
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "someone" });
    const card = { moves: [], teams: [], weeksGraded: 9, readAt: null, teamNames: {} };
    const fetch: LeagueFetch = (url) =>
      Promise.resolve(answer(200, url.includes("/draft-report") ? REPORT : card));
    render(<LeagueApp serverUrl={BASE} storage={store} fetch={fetch} now={() => 0} />);
    await openTab("Season recap");
    expect(await screen.findByText("Draft steal")).toBeTruthy();
    expect(screen.getByText("Draft bust")).toBeTruthy();
  });

  it("shows a long team name whole, with its grade and points", () => {
    const longName = "A very long team name indeed, really";
    const { container } = render(<ReportView report={REPORT} names={{ "1": longName }} />);
    expect(container.textContent).toContain(longName);
    expect(container.textContent).not.toContain("…");
    const rows = [...(container.querySelector("ol.otl-teams")?.children ?? [])];
    expect(rows).toHaveLength(REPORT.teamDrafts.length);
    expect(rows[0]?.textContent).toContain(longName);
    expect(rows[0]?.textContent).toContain("+40.0 pts");
  });
});

describe("a knocked-out team (#1579)", () => {
  it("says when it went out, and how it was graded", () => {
    const out: SeasonDraftReport = {
      ...REPORT,
      teamDrafts: [REPORT.teamDrafts[0]!, { ...REPORT.teamDrafts[1]!, outWeek: 3 }],
    };
    render(<ReportView report={out} names={{}} />);
    expect(screen.getByText("Out in week 3")).toBeTruthy();
    expect(document.body.textContent).toContain("graded on the weeks it was in");
  });

  it("says nothing of it in a saved answer or another league", () => {
    render(<ReportView report={REPORT} names={{}} />);
    expect(document.body.textContent).not.toMatch(/out in week|weeks it was in/i);
  });
});

describe("a dynasty league (#1579)", () => {
  it("says which season the grades are for, and no other league does", () => {
    render(<ReportView report={{ ...REPORT, onlySeason: "2027" }} names={{}} />);
    expect(screen.getByText("For the 2027 season only.")).toBeTruthy();
    cleanup();
    render(<ReportView report={REPORT} names={{}} />);
    expect(screen.queryByText(/season only/)).toBeNull();
  });
});

describe("players we don't rate", () => {
  const BACKER = pick({
    pickNo: 21,
    slot: 21,
    round: 3,
    team: 1,
    name: "Line Backer",
    position: "LB",
    value: 0,
    expected: 0,
    over: 0,
    unrated: true,
  });
  const WITH = { ...REPORT, picks: [...REPORT.picks, BACKER] };

  it("lists a defender as not rated, and draws no dot for him", () => {
    const { container } = render(<ReportView report={WITH} names={{}} />);
    const fold = screen.getByText("1 pick not rated").closest("details")!;
    expect(fold.textContent).toContain("Line Backer");
    expect(fold.textContent).toContain("Not rated");
    expect(fold.textContent).not.toContain("pts");
    expect(container.querySelectorAll("circle")).toHaveLength(REPORT.picks.length);
    expect(container.textContent).toContain("Neither are defenders: we don't rate them.");
    expect(
      container.querySelector(`[aria-label^="Each of the ${REPORT.picks.length} rated picks"]`),
    ).not.toBeNull();
  });

  it("says why a team of defenders has no grade", () => {
    const [first, second] = REPORT.teamDrafts;
    const none = { ...second!, grade: "", over: 0, best: null, worst: null };
    const { container } = render(
      <ReportView report={{ ...WITH, teamDrafts: [first!, none] }} names={{}} />,
    );
    const rows = container.querySelectorAll(".otv-teams > li");
    expect(rows[1]!.textContent).toContain("Not graded: only defenders drafted");
    expect(rows[1]!.querySelector(".otv-grade")).toBeNull();
    expect(rows[1]!.textContent).not.toContain("0.0 pts");
  });

  it("keeps them out of the season recap's draft awards", () => {
    expect(recapDraft(WITH)).toEqual(recapDraft(REPORT));
  });

  it("opens an answer saved before they were marked", () => {
    const { container } = render(<ReportView report={REPORT} names={{}} />);
    expect(container.textContent).not.toContain("ot rated");
  });
});

describe("a name on the report", () => {
  it("opens him, and is plain text without an id", () => {
    const report = {
      ...REPORT,
      steals: [pick({ playerId: "101", name: "Has Id" })],
      busts: [pick({ pickNo: 2, name: "No Id" })],
    };
    const { container } = render(
      <PlayerOpener platform="sleeper">
        <ReportView report={report} names={undefined} />
      </PlayerOpener>,
    );
    const names = [...container.querySelectorAll(".otl-team-name .ot-tapname")];
    expect(names.map((name) => name.textContent)).toContain("Has Id");
    expect(names.map((name) => name.textContent)).not.toContain("No Id");
    expect(container.textContent).toContain("No Id");
  });
});
