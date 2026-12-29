/** The league's kept players on the practice setup (#2111). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PracticeFetch } from "../src/practice/load";
import { PracticeApp } from "../src/practice/PracticeApp";
import { saveMine, takeMine } from "../src/site/keepers-mine";

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const ID = "1180000000000000001";
const KEPT = [
  { teamId: "1", playerId: "11", name: "Sam Stone", position: "RB", nflTeam: "BUF", round: 2 },
  { teamId: "4", playerId: "22", name: "Alex Reed", position: "WR", nflTeam: null, round: null },
];
const answer = (status: number, body: unknown) =>
  Promise.resolve({ status, json: () => Promise.resolve(body) });

const KEEPER = { keeperLeague: true, rounds: 15 };
const names = () =>
  [...document.querySelectorAll(".otp-kept > details > ul li")].map((li) => li.textContent);

function page(kept: unknown, more: object = {}) {
  const starts: Record<string, unknown>[] = [];
  const fetch = vi.fn<PracticeFetch>((url, init) => {
    if (url.includes("/keepers/players"))
      return answer(200, [{ playerId: "33", name: "Jordan Lake", position: "QB", team: "KC" }]);
    if (url.includes("/leagues/")) {
      const teams = [
        { teamId: "1", name: "Rival" },
        { teamId: "4", name: "Casey" },
      ];
      return answer(200, { teams, ...(kept === undefined ? {} : { kept }), ...more });
    }
    if (init.method === "POST")
      starts.push(JSON.parse(init.body ?? "{}") as Record<string, unknown>);
    return answer(422, { detail: "stop here" });
  });
  const data: Record<string, string> = {
    "ontheclock.league.v1": JSON.stringify({ leagueId: ID, username: "casey" }),
    "ontheclock.setup.v1": JSON.stringify({ source: { kind: "sleeper", id: ID } }),
  };
  render(
    <PracticeApp
      serverUrl="https://otc.example"
      storage={{
        getItem: (key) => data[key] ?? null,
        setItem: (key, value) => void (data[key] = value),
      }}
      fetch={fetch}
      createClient={() => ({
        start: () => undefined,
        stop: () => undefined,
        retry: () => undefined,
      })}
    />,
  );
  return { starts };
}

async function startWith(starts: unknown[]): Promise<unknown> {
  const count = starts.length;
  fireEvent.click(screen.getByRole("button", { name: "Start the practice draft" }));
  await waitFor(() => expect(starts.length).toBe(count + 1));
  return starts[count];
}

describe("kept players on the setup", () => {
  it("says how many are in, lists the person's own first, and starts with them", async () => {
    const { starts } = page(KEPT);
    await screen.findByText("Kept players: 2 of your league's are in.");
    const rows = names();
    expect(rows).toEqual([
      "WRAlex ReedYours, no pickLeave in",
      "RBSam StoneRival, round 2Leave in",
    ]);
    expect(await startWith(starts)).not.toHaveProperty("withoutKept");
  });

  it("practices without them when asked, and with them again", async () => {
    const { starts } = page(KEPT);
    const box = await screen.findByRole("checkbox", { name: "Practice without them" });
    fireEvent.click(box);
    expect(screen.getByText("Kept players are left in the draft.")).toBeTruthy();
    expect(document.querySelector(".otp-kept details")).toBeNull();
    expect(await startWith(starts)).toMatchObject({ withoutKept: true });
    await screen.findByRole("button", { name: "Start the practice draft" });
    fireEvent.click(box);
    expect(await startWith(starts)).not.toHaveProperty("withoutKept");
  });

  it("says nothing for a league without keepers, or an older server", async () => {
    for (const kept of [[], undefined]) {
      page(kept);
      await screen.findByRole("option", { name: "Rival" }, { timeout: 2000 }).catch(() => null);
      await waitFor(() => expect(screen.queryByText("Reading the league…")).toBeNull());
      expect(document.querySelector(".otp-kept")).toBeNull();
      cleanup();
    }
  });
});

describe("typing kept players in", () => {
  it("adds one by team, round and name, sends it, and keeps it for next time", async () => {
    const { starts } = page(KEPT, KEEPER);
    await screen.findByText("Kept players: 2 of your league's are in.");
    fireEvent.change(screen.getByLabelText("Round he costs"), { target: { value: "5" } });
    fireEvent.input(screen.getByLabelText("Player's name"), { target: { value: "Jor" } });
    fireEvent.click(await screen.findByRole("button", { name: /Jordan Lake/ }));
    expect(screen.getByText("Kept players: 3 of your league's are in.")).toBeTruthy();
    expect(await startWith(starts)).toMatchObject({
      kept: [{ player: "33", team: "4", round: 5 }],
    });
    cleanup();
    page(KEPT, KEEPER);
    await screen.findByText("Kept players: 3 of your league's are in.");
    fireEvent.click(screen.getByRole("button", { name: "Remove Jordan Lake" }));
    expect(screen.getByText("Kept players: 2 of your league's are in.")).toBeTruthy();
  });

  it("leaves a listed one in the draft, and keeps him again", async () => {
    const { starts } = page(KEPT, KEEPER);
    await screen.findByText("Kept players: 2 of your league's are in.");
    fireEvent.click(screen.getByRole("button", { name: "Leave in Sam Stone" }));
    expect(screen.getByText("Kept players: 1 of your league's is in.")).toBeTruthy();
    expect(await startWith(starts)).toMatchObject({
      kept: [{ player: "11", team: null, round: null }],
    });
    await screen.findByRole("button", { name: "Start the practice draft" });
    fireEvent.click(screen.getByRole("button", { name: "Keep Sam Stone" }));
    expect(await startWith(starts)).not.toHaveProperty("kept");
  });

  it("offers typing to a keeper league that lists nobody", async () => {
    page([], KEEPER);
    await screen.findByText("Kept players: none are in yet.");
    expect(screen.getByLabelText("Whose")).toBeTruthy();
    expect(screen.queryByRole("checkbox", { name: "Practice without them" })).toBeNull();
  });
});

describe("kept players of an ESPN league", () => {
  it("lists them and can practice without them", async () => {
    const starts: Record<string, unknown>[] = [];
    const league = {
      leagueId: "22",
      name: "Family",
      teams: 10,
      draftType: "snake",
      yourTeam: "Mine",
      kept: [KEPT[0], KEPT[1]],
      keptTeams: [
        { teamId: "1", name: "Rival" },
        { teamId: "4", name: "Mine" },
      ],
      yourTeamId: "4",
    };
    const fetch = vi.fn<PracticeFetch>((url, init) => {
      if (url.endsWith("/espn-leagues")) return answer(200, [league]);
      if (init.method === "POST")
        starts.push(JSON.parse(init.body ?? "{}") as Record<string, unknown>);
      return answer(422, { detail: "stop here" });
    });
    const data: Record<string, string> = {
      "ontheclock.setup.v1": JSON.stringify({ source: { kind: "espn", id: "22" } }),
    };
    render(
      <PracticeApp
        serverUrl="https://otc.example"
        storage={{
          getItem: (key) => data[key] ?? null,
          setItem: (key, value) => void (data[key] = value),
        }}
        fetch={fetch}
        createClient={() => ({
          start: () => undefined,
          stop: () => undefined,
          retry: () => undefined,
        })}
      />,
    );
    await screen.findByText("Kept players: 2 of your league's are in.");
    const rows = names();
    expect(rows).toEqual([
      "WRAlex ReedYours, no pickLeave in",
      "RBSam StoneRival, round 2Leave in",
    ]);
    fireEvent.click(screen.getByRole("checkbox", { name: "Practice without them" }));
    expect(await startWith(starts)).toMatchObject({ espnLeague: "22", withoutKept: true });
  });
});

describe("your own keepers from the Keepers page", () => {
  const advise = (round = 3) =>
    saveMine(`sleeper:${ID}`, [{ player: "44", name: "Kit Lane", position: "TE", round }]);
  const mine = "TEKit LaneYours, round 3, from your Keepers pageRemove";

  it("are filled in, started with, and stay out once removed", async () => {
    advise();
    const { starts } = page([], KEEPER);
    await screen.findByText("Kept players: 1 of your league's is in.");
    expect(names()).toEqual([mine]);
    expect(await startWith(starts)).toMatchObject({
      kept: [{ player: "44", team: "4", round: 3 }],
    });
    fireEvent.click(await screen.findByRole("button", { name: "Remove Kit Lane" }));
    cleanup();
    advise(); // the same advice again changes nothing
    page([], KEEPER);
    await screen.findByText("Kept players: none are in yet.");
  });

  it("follow the Keepers page's newer advice, beside what was typed", async () => {
    advise();
    page([], KEEPER);
    await screen.findByText("Kept players: 1 of your league's is in.");
    fireEvent.input(screen.getByLabelText("Player's name"), { target: { value: "Jor" } });
    fireEvent.click(await screen.findByRole("button", { name: /Jordan Lake/ }));
    cleanup();
    advise(5);
    page([], KEEPER);
    await waitFor(() =>
      expect(names().join(" ")).toContain("Yours, round 5, from your Keepers page"),
    );
    expect(names().join(" ")).toContain("Jordan Lake");
    expect(names().join(" ")).not.toContain("round 3");
  });

  it.each([
    ["the league already lists yours", KEPT, KEEPER],
    ["the league keeps nobody", [], { keeperLeague: false, rounds: 15 }],
  ])("are not filled in when %s", async (_, kept, more) => {
    advise();
    page(kept, more);
    await screen.findByRole("button", { name: "Start the practice draft" });
    await waitFor(() => expect(screen.queryByText("Reading the league…")).toBeNull());
    expect(screen.queryByText("Kit Lane")).toBeNull();
    expect(takeMine(`sleeper:${ID}`)).not.toBeNull();
  });
});
