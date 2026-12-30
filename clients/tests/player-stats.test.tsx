// @vitest-environment happy-dom
/** The stats page (issue #2879): sorting both ways, "At least", the address in and out,
 * my players and free ones in a Sleeper and an ESPN league, and saving. */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { MoreOut, PlayerStatsOut, StatRowOut } from "../src/core/api.gen";
import { queryOf, START, viewOf } from "../src/playerstats/address";
import { COLUMNS, csvOf, filtered, groupsFor, sorted, valueOf } from "../src/playerstats/columns";
import { statsPath } from "../src/playerstats/load";
import { questionOf, StatsApp } from "../src/playerstats/StatsApp";
import { PAGE, tint } from "../src/playerstats/Table";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const row = (n: number, more: Partial<StatRowOut> = {}): StatRowOut => ({
  playerId: `${n}`,
  name: `Player ${n}`,
  position: "RB",
  team: "KC",
  clubs: [],
  games: 10,
  points: 100 - n,
  completions: null,
  attempts: null,
  passYards: null,
  passTouchdowns: null,
  interceptions: null,
  carries: n,
  rushYards: 5 * n,
  rushTouchdowns: 1,
  targets: 2,
  catches: 1,
  recYards: 10,
  recTouchdowns: 0,
  snaps: null,
  nearGoal: null,
  ...more,
});

const stats = (more: Partial<PlayerStatsOut> = {}): PlayerStatsOut => ({
  season: 2026,
  firstSeason: 1999,
  lastSeason: 2026,
  source: "weeks",
  latestWeek: 16,
  firstWeek: 1,
  endWeek: 16,
  per: "total",
  hidden: 0,
  closed: null,
  players: [row(1), row(2), row(3, { carries: null })],
  ...more,
});

const teams = [
  {
    teamId: "1",
    mine: true,
    label: "Mine",
    players: [{ playerId: "1", name: "Player 1", position: "RB", team: "KC" }],
  },
  {
    teamId: "2",
    mine: false,
    label: "Them",
    players: [{ playerId: "2", name: "Player 2", position: "RB", team: "KC" }],
  },
];

function store(saved: Record<string, string> = {}) {
  const kept = new Map(
    Object.entries({ "ontheclock.dashboard.v1": JSON.stringify({ token: "key" }), ...saved }),
  );
  return {
    getItem: (k: string) => kept.get(k) ?? null,
    setItem: (k: string, v: string) => void kept.set(k, v),
    removeItem: (k: string) => void kept.delete(k),
  };
}

const SLEEPER = { "ontheclock.league.v1": JSON.stringify({ leagueId: "1234567", username: "me" }) };
const ESPN = { "ontheclock.league.platform.v1": "espn", "ontheclock.league.espn.v1": "77" };

function server(body: PlayerStatsOut, asked: string[] = []) {
  return (url: string) => {
    const mine = url.includes("/api/v1/stats/players");
    if (mine) asked.push(url);
    const league = { week: 4, weeksCounted: 14, teams };
    return Promise.resolve({ status: 200, json: () => Promise.resolve(mine ? body : league) });
  };
}

const page = (body = stats(), search = "", saved = {}, asked: string[] = []) =>
  render(
    <StatsApp
      serverUrl="https://x.test"
      storage={store(saved)}
      fetch={server(body, asked)}
      search={search}
    />,
  );

const names = (): string[] =>
  [...document.querySelectorAll(".otps-name")].map((name) => name.textContent ?? "");

const press = (said: string): void => {
  fireEvent.click(screen.getByRole("button", { name: said }));
};

describe("sorting and filtering", () => {
  const rows = [row(2), row(1), row(3, { carries: null, name: "Ámon Ra" })];

  it("sorts every column both ways, the unknown last", () => {
    for (const column of COLUMNS) {
      for (const dir of ["up", "down"] as const) {
        const values = sorted(rows, column.key, dir).map((r) => valueOf(r, column.key));
        const known = values.filter((v) => v !== null);
        expect(values.slice(0, known.length)).toEqual(known);
        expect(known).toEqual([...known].sort((a, b) => (dir === "up" ? a - b : b - a)));
      }
    }
    expect(sorted(rows, "name", "up").map((r) => r.name)[0]).toBe("Ámon Ra");
  });

  it("keeps those at least so high, and those whose name has the letters", () => {
    const kept = filtered(rows, { q: "", min: 2, sort: "carries" });
    expect(kept.map((r) => r.playerId)).toEqual(["2"]);
    expect(filtered(rows, { q: "amon", min: null, sort: "points" })).toHaveLength(1);
  });

  it("writes a spreadsheet with an empty cell for the unknown and no formulas", () => {
    const text = csvOf([row(1, { name: "=HYPER, Joe" })], "RB");
    const [head, line] = text.slice(1).split("\r\n");
    expect(head?.startsWith("Player,Position,Team,Games,Points,Carries")).toBe(true);
    expect(line?.startsWith('"\'=HYPER, Joe",RB,KC,10,99,1,5,1')).toBe(true);
    expect(line?.endsWith(",,")).toBe(true);
  });

  it("begins with what the position is read for", () => {
    expect(groupsFor("QB")[1]?.label).toBe("Passing");
    expect(groupsFor("WR")[1]?.label).toBe("Receiving");
    expect(groupsFor("RB")[1]?.label).toBe("Rushing");
    expect(tint(null, 10)).toBeUndefined();
    expect(tint(5, 10)).toContain("50%");
  });
});

describe("the address", () => {
  it("goes out and comes back the same", () => {
    const view = viewOf("?season=2023&position=RB&per=game&sort=carries&dir=up&min=10&q=a");
    expect([view.season, view.position, view.per, view.min]).toEqual([2023, "RB", "game", 10]);
    expect(viewOf(queryOf(view))).toEqual(view);
    expect(queryOf(START)).toBe("");
    expect(viewOf("?season=1800&sort=nope&min=x&position=K")).toEqual(START);
  });

  it("asks for the last four weeks once the latest is known", () => {
    const view = { ...START, last4: true };
    expect(questionOf(view, store(), 16).from).toBe(13);
    expect(questionOf(view, store(), null).from).toBeNull();
    expect(statsPath(questionOf(view, store(), 16))).toContain("from=13");
  });
});

describe("the page", () => {
  it("says on one button how the choices behind it are set", async () => {
    page(stats());
    await screen.findByText("Player 1");
    const more = screen.getByRole("button", { name: "PPR, total" });
    expect(more.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(more);
    press("A game");
    const now = screen.getByRole("button", { name: "PPR, a game" });
    expect(now.getAttribute("aria-expanded")).toBe("true");
  });

  it("gets to weeks 10 to 16, backs, carries a game in four presses", async () => {
    const asked: string[] = [];
    page(stats(), "", {}, asked);
    await screen.findByText("Player 1");
    fireEvent.change(screen.getByLabelText("From week"), { target: { value: "10" } });
    press("RB");
    press("A game");
    fireEvent.click(await screen.findByRole("button", { name: "Rushing Carries" }));
    expect(asked.at(-1)).toContain("from=10");
    expect(asked.at(-1)).toContain("position=RB");
    expect(asked.at(-1)).toContain("per=game");
    expect(names()).toEqual(["Player 2", "Player 1", "Player 3"]);
    press("Rushing Carries");
    expect(names()).toEqual(["Player 1", "Player 2", "Player 3"]);
  });

  it("keeps At least on the sorted column", async () => {
    page(stats(), "?sort=carries");
    await screen.findByText("Player 1");
    fireEvent.input(screen.getByLabelText("At least, carries"), { target: { value: "2" } });
    expect(names()).toEqual(["Player 2"]);
  });

  it("hides the weeks for a finished season, and says what the oldest keep", async () => {
    page(stats({ season: 1999, source: "best", latestWeek: 0 }), "?season=1999");
    await screen.findByText(/only about the best 60/);
    expect(screen.queryByLabelText("From week")).toBeNull();
    expect(screen.queryByRole("group", { name: "Whose players" })).toBeNull();
  });

  it.each([
    ["Sleeper", SLEEPER],
    ["ESPN", ESPN],
  ])("narrows to mine and to the free ones in a %s league", async (_, saved) => {
    page(stats(), "", saved);
    const whose = await screen.findByRole("group", { name: "Whose players" });
    fireEvent.click(within(whose).getByRole("button", { name: "My players" }));
    expect(names()).toEqual(["Player 1"]);
    fireEvent.click(screen.getByRole("button", { name: "Free in my league" }));
    expect(names()).toEqual(["Player 3"]);
  });

  it("gives a face and a view in an old season to whoever is still around", async () => {
    const players = [row(1), row(2, { playerId: "00-0026158" })];
    page(stats({ season: 2019, source: "best", latestWeek: 0, players }), "?season=2019");
    await screen.findByText("Player 1");
    screen.getByRole("button", { name: "Player 1, player details" });
    expect(screen.queryByRole("button", { name: "Player 2, player details" })).toBeNull();
  });

  it("shows 50 at first, and opens at the player the address asks for", async () => {
    const many = Array.from({ length: 80 }, (_, i) => row(i + 1));
    page(stats({ players: many }), "?player=Player%2070");
    await screen.findByText("Player 70");
    expect(names()).toHaveLength(70);
    expect(document.querySelector('[data-at="true"]')?.textContent).toContain("Player 70");
    cleanup();
    page(stats({ players: many }));
    await screen.findByText("Player 1");
    expect(names()).toHaveLength(PAGE);
    press("Show more");
    expect(names()).toHaveLength(80);
  });

  it("says who changed clubs and writes a dash for the unknown", async () => {
    page(stats({ players: [row(1, { clubs: ["NYJ", "KC"] })] }));
    await screen.findByText("Player 1");
    expect(screen.getByTitle("Played for NYJ and KC").textContent).toContain("–");
  });

  it("asks to sign in without a key", async () => {
    const fetch = () => Promise.resolve({ status: 401, json: () => Promise.resolve({}) });
    render(<StatsApp serverUrl="https://x.test" storage={store()} fetch={fetch} />);
    await screen.findByText("Sign in to see player stats");
  });
});

const extra = (given: Partial<MoreOut> = {}): MoreOut => ({
  recFirstDowns: 4,
  rushFirstDowns: 8,
  drops: 1,
  brokenTackles: 3,
  afterContact: 90,
  sacks: null,
  catchDepth: -1.5,
  yacCatch: 6,
  yardsTarget: 7,
  yardsCarry: 4.3,
  yardsAttempt: null,
  completionRate: null,
  tdRate: null,
  intRate: null,
  targetShare: 12.5,
  carryShare: 55,
  few: [],
  ...given,
});

describe("the More numbers", () => {
  const withMore = (more: Partial<PlayerStatsOut> = {}): PlayerStatsOut =>
    stats({
      players: [
        row(1, { more: extra({ yardsCarry: 4 }) }),
        row(2, { more: extra({ yardsCarry: 9, few: ["carries"] }) }),
        row(3, { more: extra({ yardsCarry: 5 }) }),
      ],
      moreFrom: 2022,
      ...more,
    });

  it("asks only when it is on, and for the chart", () => {
    expect(statsPath(questionOf(START, store(), null))).not.toContain("more");
    expect(statsPath(questionOf({ ...START, more: true }, store(), null))).toContain("more=1");
    expect(statsPath(questionOf({ ...START, chart: true }, store(), null))).toContain("more=1");
  });

  it("is kept in the address", () => {
    expect(queryOf({ ...START, more: true })).toBe("?more=1");
    expect(viewOf("?more=1&sort=yardsCarry")).toMatchObject({ more: true, sort: "yardsCarry" });
    expect(queryOf(START)).toBe("");
  });

  it("puts a rate of few tries after the others, either way", () => {
    const rows = withMore().players;
    expect(sorted(rows, "yardsCarry", "down").map((r) => r.playerId)).toEqual(["3", "1", "2"]);
    expect(sorted(rows, "yardsCarry", "up").map((r) => r.playerId)).toEqual(["1", "3", "2"]);
  });

  it("saves the columns on show", () => {
    const [head, first] = csvOf([row(1, { more: extra() })], "WR", true).split("\n");
    expect(head).toContain("Share of team's throws");
    expect(head).not.toContain("Receiving touchdowns");
    expect(first).toContain("12.5");
    expect(first).toContain("-1.5");
  });

  it("swaps the columns on a press, and explains the sorted one", async () => {
    page(withMore(), "?position=RB");
    await screen.findByRole("table");
    press("More numbers");
    fireEvent.click(await screen.findByRole("button", { name: "Rushing Yards a carry" }));
    expect(screen.getByText("Yards a carry: Rushing yards for each carry.", { exact: false }));
    expect(names()).toEqual(["Player 3", "Player 1", "Player 2"]);
    expect(document.querySelectorAll("td[data-few]")).toHaveLength(1);
    expect(document.body.textContent).toContain("4.0");
  });

  it("says when an old season has no More numbers", async () => {
    page(stats({ source: "best", moreFrom: 2022 }), "?more=1&sort=yardsCarry&season=2001");
    await screen.findByRole("table");
    expect(document.body.textContent).toContain("More numbers start in 2022.");
    expect(screen.queryByRole("button", { name: "Rushing Yards a carry" })).toBeNull();
  });
});
