import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { WaiverAdvice, WaiverPlayer, WaiverStartSit } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import { ESPN_CHOICE_KEY, saveChoice, type LeagueFetch } from "../src/league/load";
import { closeText, StartSitPanel, StartSitView, verdict } from "../src/league/StartSit";

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const LEAGUE = "1180208371531350016";
const NOW = Date.parse("2026-10-14T18:00:00Z");

function player(id: string, name: string, extra: Partial<WaiverPlayer> = {}): WaiverPlayer {
  return {
    playerId: id,
    name,
    position: "RB",
    team: "KC",
    injury: null,
    perGame: 10,
    updatedAt: null,
    projected: 10,
    ...extra,
  };
}

const ROSTER = [
  player("q", "Quinn Arm", { position: "QB", projected: 21.4 }),
  player("a", "Ann Runner", { projected: 14.2 }),
  player("b", "Bo Back", { projected: 9.1 }),
  player("c", "Cy Carry", { projected: 8.6, injury: "Questionable" }),
  player("o", "Ozzy Out", { projected: 0, injury: "Out" }),
];

const PLAN: WaiverStartSit = {
  starters: ["q", "a", "b"],
  total: 44.7,
  setLineup: ["q", "a", "o"],
  setTotal: 35.6,
  start: ["b"],
  sit: ["o"],
  gain: 9.1,
  confident: true,
  calls: [
    { playerId: "b", margin: 0.5, instead: "c", close: true },
    { playerId: "a", margin: 5.1, instead: "c", close: false },
    { playerId: "q", margin: 21.4, instead: null, close: false },
  ],
};

function advice(startSit: WaiverStartSit | null): WaiverAdvice {
  return {
    week: 6,
    budgetLeft: null,
    projectionsAt: "2026-10-14T16:00:00Z",
    starters: ["q", "a", "b"],
    roster: ROSTER,
    moves: [],
    trending: [],
    trendingAt: null,
    newsWindow: null,
    refreshSeconds: null,
    startSit,
  };
}

const byId = new Map(ROSTER.map((p) => [p.playerId, p]));

describe("start/sit words", () => {
  it("says what to change and what it adds", () => {
    expect(verdict(PLAN, byId)).toBe(
      "1 change adds 9.1 projected points (35.6 now, 44.7 after). Start Bo Back; sit Ozzy Out.",
    );
    expect(verdict({ ...PLAN, setLineup: null, setTotal: null, start: [], sit: [] }, byId)).toBe(
      "Your best lineup this week: 44.7 projected points.",
    );
    expect(verdict({ ...PLAN, start: [], sit: [], gain: 0 }, byId)).toBe(
      "Your lineup is already the best one: 44.7 projected points. No changes.",
    );
  });

  it("calls a small gain too small to trust, and an open seat by name", () => {
    const small = { ...PLAN, gain: 1.5, confident: false, sit: [] };
    expect(verdict(small, byId)).toBe(
      "Your lineup is close to the best one: 1 change would add only 1.5 projected points, " +
        "too little to trust (see below). Start Bo Back; sit nobody (an open seat).",
    );
  });

  it("names close calls", () => {
    expect(closeText(PLAN.calls[0]!, byId)).toBe("Bo Back over Cy Carry");
    expect(closeText(PLAN.calls[2]!, byId)).toBe("Quinn Arm is your only option for that seat.");
    expect(closeText({ playerId: "zz", margin: 0, instead: "yy", close: true }, byId)).toBe(
      "zz over yy",
    );
  });
});

describe("start/sit view", () => {
  it("shows the verdict, changes, close calls and the lineup", () => {
    render(<StartSitView advice={advice(PLAN)} now={NOW} onRefresh={() => undefined} />);
    expect(screen.getByRole("status").textContent).toContain("1 change adds 9.1");
    expect(screen.getByText("Start Bo Back")).toBeTruthy();
    expect(screen.getByText("Sit Ozzy Out")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Close calls" })).toBeTruthy();
    expect(screen.getByText("Bo Back over Cy Carry")).toBeTruthy();
    const rows = screen.getAllByRole("row").map((r) => r.textContent);
    expect(rows[1]).toContain("Quinn Arm");
    expect(rows[1]).toContain("Starting");
    expect(rows.find((r) => r?.includes("Bo Back"))).toContain("Move in");
    expect(rows.find((r) => r?.includes("Ozzy Out"))).toContain("Move out");
    expect(rows.find((r) => r?.includes("Cy Carry"))).toContain("(Questionable)");
    expect(rows.find((r) => r?.includes("Cy Carry"))).toContain("Bench");
    expect(screen.getByText(/Projections 2 h old/)).toBeTruthy();
  });

  it("works without a set lineup and without close calls", () => {
    const plan = {
      ...PLAN,
      setLineup: null,
      setTotal: null,
      start: [],
      sit: [],
      gain: 0,
      confident: false,
      calls: PLAN.calls.slice(1),
    };
    render(<StartSitView advice={advice(plan)} now={NOW} onRefresh={() => undefined} />);
    expect(screen.queryByRole("heading", { name: "Close calls" })).toBeNull();
    const rows = screen.getAllByRole("row").map((r) => r.textContent);
    expect(rows[0]).toContain("Lineup");
    expect(rows.find((r) => r?.includes("Bo Back"))).toContain("Start");
  });

  it("says so when the server sent no lineup advice", () => {
    render(<StartSitView advice={advice(null)} now={NOW} onRefresh={() => undefined} />);
    expect(screen.getByText(/didn't send lineup advice/)).toBeTruthy();
  });
});

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function server(routes: Record<string, { status: number; body: unknown }>) {
  const urls: string[] = [];
  const fetch: LeagueFetch = (url) => {
    urls.push(url);
    const path = url.replace("https://otc.example", "");
    const route = Object.entries(routes).find(([prefix]) => path.startsWith(prefix))?.[1];
    const { status, body } = route ?? { status: 404, body: {} };
    return Promise.resolve({ status, json: () => Promise.resolve(body) });
  };
  return { fetch, urls };
}

function panel(platform: "sleeper" | "espn", store: Store, fetch: LeagueFetch) {
  return render(
    <StartSitPanel
      serverUrl="https://otc.example"
      storage={store}
      fetch={fetch}
      now={() => NOW}
      token={TOKEN}
      platform={platform}
    />,
  );
}

describe("start/sit panel", () => {
  it("reads the Sleeper league chosen on the Waivers tab, and refreshes", async () => {
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "someone" });
    const { fetch, urls } = server({
      [`/api/v1/sleeper/leagues/${LEAGUE}/waivers`]: { status: 200, body: advice(PLAN) },
    });
    panel("sleeper", store, fetch);
    await waitFor(() => expect(screen.getByText("Start Bo Back")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await waitFor(() => expect(urls.at(-1)).toContain("refresh=true"));
  });

  it("asks for a Sleeper league first", () => {
    panel("sleeper", new Store(), server({}).fetch);
    expect(screen.getByText(/Pick your Sleeper league on the Waivers tab/)).toBeTruthy();
  });

  it("reads the ESPN league kept, or the newest", async () => {
    const store = new Store();
    store.setItem(ESPN_CHOICE_KEY, "22");
    const kept = [
      { leagueId: "11", season: 2026, readAt: "2026-10-14T17:00:00Z" },
      { leagueId: "22", season: 2026, readAt: "2026-10-14T16:00:00Z" },
    ];
    const { fetch, urls } = server({
      "/api/v1/espn/leagues/22/waivers": { status: 200, body: advice(PLAN) },
      "/api/v1/espn/leagues": { status: 200, body: kept },
    });
    panel("espn", store, fetch);
    await waitFor(() => expect(screen.getByText("Start Bo Back")).toBeTruthy());
    expect(urls.some((u) => u.endsWith("/espn/leagues/22/waivers"))).toBe(true);
  });

  it("explains a missing ESPN league, a missing key, and a failure", async () => {
    panel("espn", new Store(), server({ "/api/v1/espn/leagues": { status: 200, body: [] } }).fetch);
    await waitFor(() => expect(screen.getByText(/No ESPN league yet/)).toBeTruthy());
    cleanup();
    panel("espn", new Store(), server({ "/api/v1/espn/leagues": { status: 401, body: {} } }).fetch);
    await waitFor(() => expect(screen.getByText(/access key on the Waivers tab/)).toBeTruthy());
    cleanup();
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "someone" });
    panel("sleeper", store, server({ "/api": { status: 500, body: {} } }).fetch);
    await waitFor(() => expect(screen.getByRole("alert")).toBeTruthy());
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("is a tab on the league page", async () => {
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "someone" });
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    const { fetch } = server({
      [`/api/v1/sleeper/leagues/${LEAGUE}/waivers`]: { status: 200, body: advice(PLAN) },
    });
    render(
      <LeagueApp serverUrl="https://otc.example" storage={store} fetch={fetch} now={() => NOW} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Start/sit" }));
    await waitFor(() => expect(screen.getByText("Week 6 start/sit")).toBeTruthy());
  });
});
