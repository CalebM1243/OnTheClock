/** Touchdown luck (issue #2208): the table's page. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import type { KeepersFetch } from "../src/keepers/load";
import { forgetAccountProbe } from "../src/site/account-probe";
import { listed } from "../src/site/jump-list";
import { askLuck, type TouchdownLineOut } from "../src/touchdowns/load";
import { markOf } from "../src/touchdowns/mine";
import { TouchdownsApp } from "../src/touchdowns/TouchdownsApp";

afterEach(cleanup);
beforeEach(forgetAccountProbe);

const SERVER = "https://otc.example";

function store(league = false) {
  const map = new Map<string, string>([
    [
      "ontheclock.dashboard.v1",
      JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
    ],
  ]);
  if (league) {
    map.set(
      "ontheclock.league.v1",
      JSON.stringify({ leagueId: "118000000000000001", username: "me" }),
    );
  }
  return {
    getItem: (k: string) => map.get(k) ?? null,
    setItem: (k: string, v: string) => void map.set(k, v),
  };
}

function line(id: string, name: string, difference: number): TouchdownLineOut {
  return {
    playerId: id,
    name,
    position: "RB",
    team: "KC",
    games: 9,
    touchdowns: 11,
    expected: 11 - difference,
    difference,
    points: 120.5,
    expectedPoints: 100,
  };
}

const TABLE = {
  season: 2026,
  throughWeek: 12,
  more: [line("1", "Ann Back", 4.8), line("2", "Bo Wide", 1.2)],
  fewer: [line("3", "Cy Tight", -2.4)],
};

const LEAGUE = {
  week: 13,
  weeksCounted: 12,
  maxPlayers: 16,
  teams: [
    { teamId: "1", mine: true, label: "Me", players: [{ playerId: "1" }], reserve: [] },
    { teamId: "2", mine: false, label: "Them", players: [{ playerId: "3" }], reserve: [] },
  ],
};

function server(table: unknown = TABLE, status = 200) {
  const asked: string[] = [];
  const fetch: KeepersFetch = (url) => {
    asked.push(url.replace(SERVER, ""));
    const league = url.includes("trade-league");
    return Promise.resolve({
      status: league ? 200 : status,
      json: () => Promise.resolve(league ? LEAGUE : table),
    });
  };
  return { fetch, asked };
}

function open(from = server(), league = false) {
  render(<TouchdownsApp serverUrl={SERVER} storage={store(league)} fetch={from.fetch} />);
  return from;
}

describe("touchdown luck", () => {
  it("lists both sides with both numbers and says how old they are", async () => {
    open();
    await screen.findByRole("heading", { name: "Scored more than his chances" });
    screen.getByRole("heading", { name: "Scored fewer" });
    screen.getByText("2026 season, through week 12. This can be a day or two behind.");
    screen.getByText("11 touchdowns, 6.2 expected, in 9 games. 120.5 points, 100.0 expected.");
    const bars = [...document.querySelectorAll<HTMLElement>(".ot-td-bar i")];
    expect(bars.map((b) => b.style.width)).toEqual(["50.0%", "12.5%", "25.0%"]);
    expect(document.body.textContent).toContain("CC BY-SA 4.0");
    expect(document.body.textContent).not.toMatch(/buy low|is due/i);
  });

  it("asks again for another group or the last four weeks", async () => {
    const from = open();
    await screen.findByRole("heading", { name: "Scored fewer" });
    fireEvent.change(screen.getByLabelText("Who"), { target: { value: "qb" } });
    fireEvent.change(screen.getByLabelText("Weeks"), { target: { value: "4" } });
    await waitFor(() => expect(from.asked).toContain("/api/v1/touchdown-luck?position=qb&weeks=4"));
  });

  it("marks yours and the free ones with a Sleeper league chosen", async () => {
    open(server(), true);
    await screen.findByText("Yours");
    expect([...document.querySelectorAll(".ot-td-mark")].map((m) => m.textContent)).toEqual([
      "Yours",
      "Free",
    ]);
    expect(markOf(null, line("1", "Ann Back", 1))).toBeNull();
  });

  it("marks an ESPN league's players, and calls no unmatched one free", async () => {
    const asked: string[] = [];
    const fetch: KeepersFetch = (url) => {
      const path = url.replace(SERVER, "");
      asked.push(path);
      const body = path.endsWith("/rostered")
        ? { ready: true, mine: ["3"], taken: ["3"], unmatched: ["Bo Wide"] }
        : path.includes("espn")
          ? [{ leagueId: "77", season: 2026, teamId: 1, readAt: "2026-12-01T00:00:00Z" }]
          : TABLE;
      return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
    };
    const kept = store();
    kept.setItem("ontheclock.league.platform.v1", "espn");
    render(<TouchdownsApp serverUrl={SERVER} storage={kept} fetch={fetch} />);
    await screen.findByText("Yours");
    expect([...document.querySelectorAll(".ot-td-mark")].map((m) => m.textContent)).toEqual([
      "Free",
      "Yours",
    ]);
    expect(asked).toContain("/api/v1/espn/leagues/77/rostered");
  });

  it("says when nobody has enough chances", async () => {
    open(server({ ...TABLE, more: [], fewer: [] }));
    await screen.findByText("Nobody has enough chances yet. A player needs five games.");
  });

  it("shows a failure with a way to try again", async () => {
    const down = open(server({ detail: "no" }, 503));
    fireEvent.click(await screen.findByRole("button", { name: /Try again/ }));
    const table = () => down.asked.filter((p) => p.includes("touchdown-luck"));
    await waitFor(() => expect(table()).toHaveLength(2));
  });

  it("asks for a key where the server wants one", async () => {
    open(server({}, 401));
    await screen.findByRole("heading", { name: "Sign in to see touchdown luck" });
  });

  it("does not take an answer of another shape", async () => {
    const got = await askLuck(server({ more: 1 }).fetch, SERVER, "", "all", "season");
    expect(got.kind).toBe("problem");
  });

  it("is found by site search", () => {
    expect(listed("touchdown")[0]?.href).toBe("/app/touchdowns/");
    expect(listed("regression")[0]?.href).toBe("/app/touchdowns/");
  });
});
