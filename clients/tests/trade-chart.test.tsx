// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import { tradeChartCard } from "../src/share/trade-chart-card";
import { DEFAULT_SETUP, SETUP_KEY } from "../src/site/league-setup";
import { chartPath, changeWords, signed, weeksWords } from "../src/tradechart/load";
import { TradeChartApp } from "../src/tradechart/TradeChartApp";
import { CARRY_KEY, takeTrade } from "../src/tradecheck/carry";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const player = (id: string, name: string, value: number, more: object = {}) => ({
  playerId: id,
  name,
  position: "RB",
  team: "KC",
  injury: null,
  value,
  change: null,
  mine: false,
  ...more,
});

const CHART = {
  week: 9,
  weeksCounted: 6,
  late: false,
  projectionsAt: null,
  players: [
    player("1", "Top Back", 100, { change: 3 }),
    player("2", "Next Back", 30, { change: -2, mine: true }),
    player("3", "Third Back", 30, { position: "WR" }),
  ],
};

function store(): TextStore & { kept: Map<string, string> } {
  const kept = new Map<string, string>();
  return {
    kept,
    getItem: (key) => kept.get(key) ?? null,
    setItem: (key, value) => void kept.set(key, value),
  };
}

interface Said {
  readonly status: number;
  readonly body: unknown;
}

function server(chart: Said, owners: Said = { status: 404, body: {} }) {
  return vi.fn((url: string, _init: { body?: string }) => {
    const found = url.includes("/owners")
      ? owners
      : url.includes("/trade-chart")
        ? chart
        : url.includes("/trade-check")
          ? {
              status: 200,
              body: {
                week: 9,
                weeksCounted: 6,
                change: -6,
                withTeam: false,
                give: [],
                get: [],
                dropped: [],
                projectionsAt: null,
                notes: [],
              },
            }
          : { status: 404, body: {} };
    return Promise.resolve({ status: found.status, json: () => Promise.resolve(found.body) });
  });
}

function open(chart: unknown = CHART, status = 200, storage = store(), owners?: Said) {
  const fetch = server({ status, body: chart }, owners);
  render(<TradeChartApp serverUrl="https://h.test" storage={storage} fetch={fetch} />);
  return { fetch, storage };
}

const tap = async (name: string): Promise<void> => {
  fireEvent.click(await screen.findByRole("button", { name }));
};

const trade = () => within(screen.getByRole("region", { name: "Your trade" }));

describe("the trade chart's words", () => {
  it("says the week's change and the weeks left", () => {
    expect([signed(3), signed(-2), signed(0)]).toEqual(["+3", "−2", "0"]);
    expect(changeWords(-2)).toBe("Down 2 since last week");
    expect(weeksWords(1)).toBe("the week left");
  });

  it("asks for the league's scoring and size, and whose players to mark", () => {
    const setup = { ...DEFAULT_SETUP, teams: 10 };
    expect(chartPath(setup, null)).toBe(`/api/v1/trade-chart?scoring=${setup.scoring}&teams=10`);
    expect(chartPath(setup, { leagueId: "77", username: "me" })).toContain("leagueId=77&user=me");
  });
});

describe("the trade chart page", () => {
  it("shows values, changes and your own players", async () => {
    open();
    expect(await screen.findByText("Top Back")).toBeTruthy();
    expect(screen.getByText("Up 3 since last week")).toBeTruthy();
    expect(screen.getByText("Yours")).toBeTruthy();
    expect(screen.getByText(/Values are for the 6 weeks left/)).toBeTruthy();
    expect(screen.queryByText("Most leagues don't trade any more.")).toBeNull();
  });

  it("marks your own players in an ESPN league, whatever Sleeper league was chosen", async () => {
    const storage = store();
    const setup = { ...DEFAULT_SETUP, source: { kind: "espn", id: "24681357" } };
    storage.setItem(SETUP_KEY, JSON.stringify(setup));
    storage.setItem(
      "ontheclock.league.v1",
      JSON.stringify({ leagueId: "900000000000000001", username: "me" }),
    );
    const chart = { ...CHART, players: CHART.players.map((p) => ({ ...p, mine: false })) };
    const owners = {
      known: true,
      readAt: null,
      players: { "1": { status: "yours", team: null }, "3": { status: "taken", team: "Gravy" } },
    };
    const { fetch } = open(chart, 200, storage, { status: 200, body: owners });
    const mine = await screen.findByText("Yours");
    expect(mine.closest("li")?.textContent).toContain("Top Back");
    expect(screen.getAllByText("Yours")).toHaveLength(1);
    const asked = fetch.mock.calls.map((call) => call[0]);
    expect(asked.find((url) => url.includes("/trade-chart"))).not.toContain("leagueId");
    expect(asked.some((url) => url.includes("/espn/leagues/24681357/owners?ids="))).toBe(true);
  });

  it("marks nobody when the ESPN league can't be read", async () => {
    const storage = store();
    const setup = { ...DEFAULT_SETUP, source: { kind: "espn", id: "13572468" } };
    storage.setItem(SETUP_KEY, JSON.stringify(setup));
    const chart = { ...CHART, players: CHART.players.map((p) => ({ ...p, mine: false })) };
    const { fetch } = open(chart, 200, storage);
    expect(await screen.findByText("Top Back")).toBeTruthy();
    await waitFor(() => expect(fetch.mock.calls.some((c) => c[0].includes("/owners"))).toBe(true));
    expect(screen.queryByText("Yours")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("adds up both sides and warns when one has more players", async () => {
    const { fetch, storage } = open();
    await tap("Give Top Back");
    await tap("Get Next Back");
    expect(screen.queryByText(/Two times 30/)).toBeNull();
    await tap("Get Third Back");
    expect(screen.getByText(/Two times 30 isn't 60/)).toBeTruthy();
    expect(await screen.findByText(/The trade check says: You give more/)).toBeTruthy();
    expect(trade().getByText("60")).toBeTruthy();
    const sent = fetch.mock.calls.find(([url]) => url.includes("/trade-check"));
    expect(JSON.parse(sent?.[1].body ?? "{}")).toMatchObject({ give: ["1"], get: ["2", "3"] });
    fireEvent.click(screen.getByRole("link", { name: "Check it fully" }));
    expect(takeTrade(storage).get.map((p) => p.playerId)).toEqual(["2", "3"]);
    expect(storage.kept.get(CARRY_KEY)).toBe("");
  });

  it("opens a player from his row without putting him in the trade", async () => {
    open();
    const give = await screen.findAllByRole("button", { name: /^Give / });
    const name = give[0]?.getAttribute("aria-label")?.slice("Give ".length) ?? "";
    const row = give[0]?.closest("li") as HTMLElement;
    const buttons = within(row).getAllByRole("button");
    expect(buttons.map((b) => b.getAttribute("aria-label"))).toEqual([
      `${name}, player details`,
      `Give ${name}`,
      `Get ${name}`,
    ]);
    expect(row.querySelector('img[src*="sleepercdn.com"]')).toBeTruthy();
    fireEvent.click(buttons[0] as HTMLElement);
    expect(await screen.findByRole("dialog", { name })).toBeTruthy();
    expect(trade().getAllByText("Nobody yet.")).toHaveLength(2);
  });

  it("moves a player across, takes him off and clears", async () => {
    open();
    await tap("Give Top Back");
    await tap("Get Top Back");
    expect(trade().getByRole("button", { name: "Remove Top Back" })).toBeTruthy();
    await tap("Get Top Back");
    expect(trade().queryByRole("button", { name: "Remove Top Back" })).toBeNull();
    await tap("Give Top Back");
    await tap("Clear");
    expect(trade().queryByRole("button", { name: "Remove Top Back" })).toBeNull();
  });

  it("has a column for each position on a wide screen", async () => {
    open();
    expect(await screen.findByRole("region", { name: "WR" })).toBeTruthy();
    expect(screen.queryByRole("group", { name: "Position" })).toBeNull();
  });

  it("filters one list by position on a narrow one", async () => {
    vi.stubGlobal("matchMedia", () => ({
      matches: false,
      addEventListener: () => {},
      removeEventListener: () => {},
    }));
    open();
    await tap("WR");
    expect(screen.queryByRole("button", { name: "Give Top Back" })).toBeNull();
    expect(screen.getByRole("button", { name: "Give Third Back" })).toBeTruthy();
  });

  it("says late in the season that most leagues don't trade", async () => {
    open({ ...CHART, late: true });
    expect(await screen.findByText("Most leagues don't trade any more.")).toBeTruthy();
  });

  it("offers to try again when our side fails", async () => {
    open({}, 503);
    expect(await screen.findByRole("button", { name: "Try again" })).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toContain("We couldn't load the trade chart");
  });

  it("says when it opens again outside the season", async () => {
    open({ detail: "The trade chart opens with week 1 of the season." }, 409);
    expect(await screen.findByRole("alert")).toHaveProperty(
      "textContent",
      "The trade chart opens with week 1 of the season.",
    );
  });
});

describe("the trade chart's picture", () => {
  const data = { players: CHART.players, weeks: "the 6 weeks left" };

  it("is the trade being weighed, with totals", () => {
    const card = tradeChartCard({ ...data, give: [CHART.players[0]!], get: [] });
    expect(card.alt).toContain("Give: Top Back 100, total 100.");
    expect(card.alt).toContain("Get: nobody, total 0.");
  });

  it("is the top of the chart when nobody is picked", () => {
    const card = tradeChartCard({ ...data, give: [], get: [] });
    expect(card.alt).toContain("The top ten: Top Back 100, Next Back 30, Third Back 30.");
  });

  it("draws every name", () => {
    const drawn: string[] = [];
    const context = new Proxy(
      {
        fillText: (text: string) => void drawn.push(text),
        measureText: (text: string) => ({ width: text.length * 10 }),
      },
      {
        get: (real, name) =>
          name in real
            ? real[name as keyof typeof real]
            : () => ({ addColorStop: () => undefined }),
        set: () => true,
      },
    );
    tradeChartCard({ ...data, give: [], get: [] }).draw(
      context as unknown as CanvasRenderingContext2D,
    );
    expect(drawn).toEqual(expect.arrayContaining(["Trade chart", "Top Back", "Third Back"]));
  });
});
