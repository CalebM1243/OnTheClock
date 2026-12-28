/** The league's kept players on the practice setup (#2111). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PracticeFetch } from "../src/practice/load";
import { PracticeApp } from "../src/practice/PracticeApp";

afterEach(cleanup);

const ID = "1180000000000000001";
const KEPT = [
  { teamId: "1", name: "Sam Stone", position: "RB", nflTeam: "BUF", round: 2 },
  { teamId: "4", name: "Alex Reed", position: "WR", nflTeam: null, round: null },
];
const answer = (status: number, body: unknown) =>
  Promise.resolve({ status, json: () => Promise.resolve(body) });

function page(kept: unknown) {
  const starts: Record<string, unknown>[] = [];
  const fetch = vi.fn<PracticeFetch>((url, init) => {
    if (url.includes("/leagues/")) {
      const teams = [
        { teamId: "1", name: "Rival" },
        { teamId: "4", name: "Casey" },
      ];
      return answer(200, { teams, ...(kept === undefined ? {} : { kept }) });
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
    const rows = [...document.querySelectorAll(".otp-kept li")].map((li) => li.textContent);
    expect(rows).toEqual(["WRAlex ReedYours, no pick", "RBSam StoneRival, round 2"]);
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
    const rows = [...document.querySelectorAll(".otp-kept li")].map((li) => li.textContent);
    expect(rows).toEqual(["WRAlex ReedYours, no pick", "RBSam StoneRival, round 2"]);
    fireEvent.click(screen.getByRole("checkbox", { name: "Practice without them" }));
    expect(await startWith(starts)).toMatchObject({ espnLeague: "22", withoutKept: true });
  });
});
