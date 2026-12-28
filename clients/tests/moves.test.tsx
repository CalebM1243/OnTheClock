/** Who went where (issue #2209): the page. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import type { KeepersFetch } from "../src/keepers/load";
import { askMoves, type ClubChangeOut } from "../src/moves/load";
import { MovesApp } from "../src/moves/MovesApp";
import { moveWords, numberWords, openWords } from "../src/moves/words";
import { forgetAccountProbe } from "../src/site/account-probe";
import { listed } from "../src/site/jump-list";

afterEach(cleanup);
beforeEach(forgetAccountProbe);

const SERVER = "https://otc.example";

const store = () => {
  const map = new Map([
    [
      "ontheclock.dashboard.v1",
      JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
    ],
    ["ontheclock.league.v1", JSON.stringify({ leagueId: "118000000000000001", username: "me" })],
  ]);
  return {
    getItem: (k: string) => map.get(k) ?? null,
    setItem: (k: string, v: string) => void map.set(k, v),
  };
};

const move = (over: Partial<ClubChangeOut>): ClubChangeOut => ({
  playerId: "1",
  name: "Ann Back",
  position: "RB",
  before: "NYJ",
  after: "KC",
  day: "2027-03-14",
  points: 182.4,
  place: 12,
  targetShare: 0.31,
  carryShare: 0.002,
  ...over,
});

const OUT = {
  since: "2027-03-20",
  season: 2026,
  changes: [
    move({ playerId: "2", name: "Bo Wide", position: "WR", day: "2027-03-15", after: null }),
    move({}),
  ],
};

const LEAGUE = {
  week: 1,
  weeksCounted: 0,
  teams: [{ teamId: "1", mine: true, label: "Me", players: [{ playerId: "1" }], reserve: [] }],
};

function open(out: unknown = OUT, status = 200) {
  const asked: string[] = [];
  const fetch: KeepersFetch = (url) => {
    asked.push(url);
    const league = url.includes("trade-league");
    return Promise.resolve({
      status: league ? 200 : status,
      json: () => Promise.resolve(league ? LEAGUE : out),
    });
  };
  render(<MovesApp serverUrl={SERVER} storage={store()} fetch={fetch} />);
  return asked;
}

const names = () => [...document.querySelectorAll(".ot-mv-list li")].map((l) => l.textContent);

describe("who changed clubs", () => {
  it("lists moves by day, with what was left behind", async () => {
    open();
    await screen.findByRole("heading", { name: "March 14, 2027" });
    screen.getByRole("heading", { name: "March 15, 2027" });
    screen.getByText("Now with KC, was with NYJ.");
    screen.getByText("No club. Was with NYJ.");
    expect(document.body.textContent).toContain(
      "182.4 points in 2026, RB12. He had 31% of targets there.",
    );
  });

  it("filters by position, club and your players, and says what a club lost", async () => {
    open();
    await screen.findByLabelText("Your players only");
    fireEvent.change(screen.getByLabelText("Position"), { target: { value: "WR" } });
    expect(names()).toHaveLength(1);
    screen.getByText("1 move.");
    fireEvent.change(screen.getByLabelText("Position"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Club"), { target: { value: "NYJ" } });
    screen.getByText("2 moves. The players gone from NYJ had 62% of targets.");
    fireEvent.click(screen.getByLabelText("Your players only"));
    expect(names()).toHaveLength(1);
    expect(names()[0]).toContain("Ann Back");
  });

  it("says so before the first look and when nobody has moved", async () => {
    open({ since: null, season: null, changes: [] });
    await screen.findByText("We haven't looked at the list yet. Come back tomorrow.");
    cleanup();
    open({ since: "2027-01-01", season: null, changes: [] });
    await screen.findByText("Nobody has changed clubs since we started looking.");
  });

  it("offers another try after a failure, and asks for a key where one is wanted", async () => {
    const asked = open({}, 503);
    fireEvent.click(await screen.findByRole("button", { name: /Try again/ }));
    await waitFor(() => expect(asked.filter((u) => u.includes("club-changes"))).toHaveLength(2));
    cleanup();
    open({}, 401);
    await screen.findByRole("heading", { name: "Sign in to see who went where" });
  });

  it("refuses an answer of another shape", async () => {
    const fetch: KeepersFetch = () =>
      Promise.resolve({ status: 200, json: () => Promise.resolve({ changes: 1 }) });
    expect((await askMoves(fetch, SERVER, "")).kind).toBe("problem");
  });

  it("has words for every shape of move", () => {
    expect(moveWords(move({ before: null }))).toBe("Now with KC.");
    expect(numberWords(move({ points: null }), 2026)).toBe("");
    expect(numberWords(move({ targetShare: null, carryShare: null, place: null }), 2026)).toBe(
      "182.4 points in 2026.",
    );
    expect(openWords("SF", OUT.changes)).toBe("");
  });

  it("is found by site search", () => {
    expect(listed("signed")[0]?.href).toBe("/app/moves/");
  });
});
