// @vitest-environment happy-dom
/** Rankings: everyone, only your players or only the free ones (issue #2577). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { RankingsApp } from "../src/rankings/RankingsApp";
import { amongWords, asked, query } from "../src/rankings/show";

afterEach(() => {
  cleanup();
  history.replaceState(null, "", "/app/rankings/");
});

const ranked = (rank: number, name: string, team: string) => ({
  rank,
  playerId: `p${rank}`,
  name,
  position: "RB",
  team,
  injury: null,
  opponent: "DEN",
  home: true,
  kickoff: null,
  state: "upcoming",
  points: 30 - rank,
  scored: null,
  move: null,
});

const rankings = {
  week: 4,
  weeks: 1,
  projectionsAt: null,
  closed: null,
  players: [ranked(1, "Al Held", "KC"), ranked(2, "Bo Mine", "SF"), ranked(3, "Cy Free", "NYJ")],
};

const held = (rank: number, name: string, team: string) => ({
  playerId: `p${rank}`,
  name,
  position: "RB",
  team,
});

const teams = {
  week: 4,
  weeksCounted: 14,
  teams: [
    { teamId: "1", mine: true, label: "Mine", players: [held(2, "Bo Mine", "SF")] },
    { teamId: "2", mine: false, label: "Them", players: [held(1, "Al Held", "KC")] },
  ],
};

function store(site: "sleeper" | "espn" | "none") {
  const saved = new Map([["ontheclock.dashboard.v1", JSON.stringify({ token: "key" })]]);
  if (site === "sleeper") {
    const choice = { leagueId: "1234567", username: "me", name: "Dynasty Friends" };
    saved.set("ontheclock.league.v1", JSON.stringify(choice));
  }
  if (site === "espn") {
    saved.set("ontheclock.league.platform.v1", "espn");
    saved.set("ontheclock.league.espn.v1", "77");
  }
  return {
    getItem: (k: string) => saved.get(k) ?? null,
    setItem: (k: string, v: string) => void saved.set(k, v),
    removeItem: (k: string) => void saved.delete(k),
  };
}

function server(body: unknown = rankings, teamsStatus = 200) {
  return (url: string) => {
    const found = url.includes("trade-league")
      ? { status: teamsStatus, body: teams }
      : url.includes("/api/v1/rankings")
        ? { status: 200, body }
        : { status: 404, body: {} };
    return Promise.resolve({ status: found.status, json: () => Promise.resolve(found.body) });
  };
}

function page(site: "sleeper" | "espn" | "none", search = "", fetch = server()) {
  return render(
    <RankingsApp serverUrl="https://x.test" storage={store(site)} fetch={fetch} search={search} />,
  );
}

const names = () => screen.queryAllByRole("listitem").map((li) => li.textContent);
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

describe.each(["sleeper", "espn"] as const)("in a %s league", (site) => {
  it("shows only the free or only yours, each at his rank among everyone", async () => {
    page(site);
    fireEvent.click(await screen.findByRole("button", { name: "Free" }));
    expect(names()).toHaveLength(1);
    expect(names()[0]).toMatch(/^3.*Cy Free/);
    expect(screen.getByText("Free among the best 3.")).toBeTruthy();
    expect(location.search).toBe("?show=free&position=FLEX&span=week");
    press("Mine");
    expect(names()[0]).toMatch(/^2.*Bo Mine/);
    press("Everyone");
    expect(names()).toHaveLength(3);
    await waitFor(() => expect(location.search).toBe(""));
  });
});

it("opens as the address asks, and names the league", async () => {
  page("sleeper", "?show=free&position=RB&span=rest");
  await screen.findByText("Free among the best 3.");
  expect(screen.getByRole("button", { name: "RB" }).getAttribute("aria-pressed")).toBe("true");
  const rest = screen.getByRole("button", { name: "Rest of season" });
  expect(rest.getAttribute("aria-pressed")).toBe("true");
  expect(await screen.findByText(/Teams from Dynasty Friends\./)).toBeTruthy();
});

it("says so when nobody at the position is free", async () => {
  const taken = { ...rankings, players: rankings.players.slice(0, 2) };
  page("sleeper", "?show=free&position=TE", server(taken));
  expect(await screen.findByText("No free tight end among the best 2.")).toBeTruthy();
  expect(names()).toHaveLength(0);
});

it.each([
  ["no league", "none", 200],
  ["a read that fails", "sleeper", 500],
] as const)("shows everyone and no choice with %s", async (_, site, status) => {
  page(site, "?show=free", server(rankings, status));
  await waitFor(() => expect(names()).toHaveLength(3));
  expect(screen.queryByRole("button", { name: "Mine" })).toBeNull();
});

it("filters each of the four columns on a wide screen", async () => {
  vi.stubGlobal("matchMedia", () => ({
    matches: true,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
  page("sleeper", "?show=free");
  expect(await screen.findByText("Free among the best 3.")).toBeTruthy();
  expect(screen.getByText("No free quarterback among the best 0.")).toBeTruthy();
  expect(names()).toHaveLength(1);
  expect(names()[0]).toMatch(/^3.*Cy Free/);
  press("Mine");
  expect(names()[0]).toMatch(/^2.*Bo Mine/);
  expect(location.search).toBe("?show=mine&position=four&span=week");
  vi.unstubAllGlobals();
});

it("leaves out what an address says wrongly", () => {
  expect(asked("?show=all&position=toString&span=ever")).toEqual({ show: "all" });
  const choice = { position: "K", span: "rest", scoring: "ppr", tePremium: "0" } as const;
  expect(query("mine", choice)).toBe("?show=mine&position=K&span=rest");
  expect(amongWords("mine", "K", 0, 40)).toBe("None of your players among the best 40.");
});
