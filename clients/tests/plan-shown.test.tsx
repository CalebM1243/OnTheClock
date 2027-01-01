/** The plan outside its tab (#2712): the player view, the cheat sheet and the draft record.
 * Every league and player is made up. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { BoardFetch } from "../src/board/load";
import { AddToPlan } from "../src/board/plan/AddToPlan";
import { PLAN_CHANGED } from "../src/board/plan/use-plan";
import { PlanBlock, SheetPlan } from "../src/cheatsheet/PlanBlock";
import type { DraftContext, PlanRound } from "../src/core/api.gen";
import { firstsGot } from "../src/dashboard/PlanFirsts";
import { DEFAULT_SETUP } from "../src/site/league-setup";

afterEach(cleanup);

const who = (n: number) => ({
  playerId: `sleeper:${String(n)}`,
  name: `Player ${String(n)}`,
  position: "RB",
  team: "KC",
});

function server(rounds: PlanRound[]) {
  const sent: { rounds: PlanRound[] }[] = [];
  const fetch: BoardFetch = (_url, init) => {
    if (init.method === "PUT") sent.push(JSON.parse(init.body!) as (typeof sent)[number]);
    const body = { rounds, updatedAt: "t" };
    return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
  };
  return { sent, server: { fetch, serverUrl: "https://x.test", token: "k" } };
}

const setup = { ...DEFAULT_SETUP, teams: 12, slot: 5 };

const STORE = { getItem: () => null, setItem: () => undefined, removeItem: () => undefined };

describe("Add to plan", () => {
  it("puts the player at the end of the round chosen", async () => {
    const s = server([{ round: 2, players: [who(1)], note: "" }]);
    render(<AddToPlan player={who(2)} setup={setup} server={s.server} />);
    fireEvent.change(await screen.findByRole("combobox"), { target: { value: "2" } });
    fireEvent.click(screen.getByRole("button", { name: "Add to plan" }));
    await waitFor(() => expect(s.sent).toHaveLength(1));
    expect(s.sent[0]!.rounds[0]!.players.map((p) => p.name)).toEqual(["Player 1", "Player 2"]);
  });

  it("says when the player is in the round, or the round is full", async () => {
    const full = { round: 1, players: [who(1), who(2), who(3), who(4)], note: "" };
    render(<AddToPlan player={who(9)} setup={setup} server={server([full]).server} />);
    // It starts at a round with room; the full one says so when chosen.
    expect(await screen.findByRole<HTMLSelectElement>("combobox")).toHaveProperty("value", "2");
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "1" } });
    expect(screen.getByRole("button", { name: "Round is full" })).toBeTruthy();
    cleanup();
    render(<AddToPlan player={who(1)} setup={setup} server={server([full]).server} />);
    expect(await screen.findByRole("button", { name: "In your plan" })).toBeTruthy();
  });
});

describe("a save from the player view", () => {
  it("keeps saying a refusal after the plan is read again", async () => {
    let reads = 0;
    const fetch: BoardFetch = (_url, init) => {
      const put = init.method === "PUT";
      if (!put) reads += 1;
      const body = put ? { detail: "The server is busy." } : { rounds: [], updatedAt: "t" };
      return Promise.resolve({ status: put ? 500 : 200, json: () => Promise.resolve(body) });
    };
    const to = { fetch, serverUrl: "https://x.test", token: "k" };
    render(<AddToPlan player={who(2)} setup={setup} server={to} />);
    fireEvent.click(await screen.findByRole("button", { name: "Add to plan" }));
    await waitFor(() => expect(reads).toBe(2));
    await screen.findByRole("button", { name: "Add to plan" });
    expect(screen.getByRole("status").textContent).toMatch(/^Not saved\./);
  });

  it("takes the old league's plan down when the league changes", async () => {
    let asked = 0;
    const fetch: BoardFetch = () => {
      asked += 1;
      const body = { rounds: [{ round: 1, players: [who(2)], note: "" }], updatedAt: "t" };
      const got = { status: 200, json: () => Promise.resolve(body) };
      return asked > 2 ? new Promise(() => undefined) : Promise.resolve(got);
    };
    const to = { fetch, serverUrl: "https://x.test", token: "k" };
    const drawn = render(<AddToPlan player={who(2)} setup={setup} server={to} />);
    await screen.findByRole("button", { name: "In your plan" });
    window.dispatchEvent(new Event(PLAN_CHANGED));
    await waitFor(() => expect(asked).toBe(2));
    const other = { ...setup, source: { kind: "espn" as const, id: "7" } };
    drawn.rerender(<AddToPlan player={who(2)} setup={other} server={to} />);
    await waitFor(() => expect(screen.queryByRole("button")).toBeNull());
  });
});

const AT = { season: "2027", settings: { draftType: "snake" } } as unknown as DraftContext;

describe("the cheat sheet", () => {
  it("lists each round's choices in order, and nothing without a plan", async () => {
    const draw = (rounds: PlanRound[]) =>
      render(
        <SheetPlan at={{ ...server(rounds).server, storage: STORE }} token="k" setup={setup}>
          <PlanBlock players={[]} at={AT} loadNames={undefined} />
        </SheetPlan>,
      );
    draw([{ round: 3, players: [who(1), who(2)], note: "a back" }]);
    expect(await screen.findByText("R3 · pick 29", { exact: false })).toBeTruthy();
    expect(screen.getByText("Player 1")).toBeTruthy();
    expect(screen.getAllByText("RB · KC · bye –")).toHaveLength(2);
    expect(screen.getByText("a back")).toBeTruthy();
    cleanup();
    const { container } = draw([]);
    await Promise.resolve();
    expect(container.textContent).toBe("");
  });
});

describe("the draft record", () => {
  it("counts the first choices you got", () => {
    const picks = [{ id: "sleeper:1" }, { id: "sleeper:4" }] as never;
    const rounds = [{ players: [who(1), who(2)] }, { players: [who(3), who(4)] }, {}];
    expect(firstsGot({ picks }, rounds)).toEqual({ got: 1, of: 2 });
  });
});
