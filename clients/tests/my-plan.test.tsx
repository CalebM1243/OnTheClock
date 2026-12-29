/** My plan on the Board (#2712). Every league and player is made up. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { BoardFetch } from "../src/board/load";
import { lastsUntil, leagueKey, planRows, rowTitle, spotWords } from "../src/board/plan/model";
import { PlanView } from "../src/board/plan/PlanView";
import { REPLACED } from "../src/board/plan/use-plan";
import type { BoardOut, BoardPlayer, PlanOut } from "../src/core/api.gen";
import { DEFAULT_SETUP, type LeagueSetup } from "../src/site/league-setup";

afterEach(cleanup);

const player = (n: number, name: string): BoardPlayer => ({
  playerId: `sleeper:${String(n)}`,
  name,
  position: "RB",
  team: "KC",
  points: 200,
  value: 10,
  valueRank: n,
  overallTier: 1,
  positionTier: 1,
  adp: n * 10,
  adpGap: 0,
  label: null,
  adpChange: null,
  injury: null,
  bye: null,
});
const BOARD = {
  players: [player(1, "Ann Early"), player(2, "Bo Middle"), player(3, "Cy Late")],
} as unknown as BoardOut;
const setup = (more: Partial<LeagueSetup> = {}): LeagueSetup => ({
  ...DEFAULT_SETUP,
  teams: 12,
  slot: 5,
  ...more,
});

describe("the rounds", () => {
  it("give a snake's pick numbers, and none without a spot", () => {
    expect(planRows(setup()).slice(0, 3).map(rowTitle)).toEqual([
      "Round 1, pick 5",
      "Round 2, pick 20",
      "Round 3, pick 29",
    ]);
    expect(planRows(setup({ linear: true }))[1]!.picks).toEqual([17]);
    expect(rowTitle(planRows(setup({ slot: 0 }))[0]!)).toBe("Round 1");
  });

  it("take the draft's own picks: traded ones and a third-round reversal", () => {
    const rows = planRows(setup(), [5, 8, 32]);
    expect(rows.slice(0, 3).map(rowTitle)).toEqual([
      "Round 1, picks 5 and 8",
      "Round 2, no pick",
      "Round 3, pick 32",
    ]);
  });

  it("say when the spot has changed", () => {
    expect(spotWords(5, 8)).toBe("Made for spot 5, you now pick 8th.");
    expect(spotWords(5, 5)).toBeNull();
    expect(spotWords(null, 8)).toBeNull();
    expect(spotWords(5, 0)).toBeNull();
  });

  it("keep a league's plan apart", () => {
    expect(leagueKey({ kind: "typed" })).toBe("none");
    expect(leagueKey({ kind: "espn", id: "7" })).toBe("espn:7");
  });

  it("offer who usually lasts until a pick", () => {
    expect(lastsUntil(BOARD.players, 20).map((p) => p.name)).toEqual(["Bo Middle", "Cy Late"]);
  });
});

function server(saved: Partial<PlanOut> = {}, later: Partial<PlanOut> = {}) {
  const sent: { rounds: { players: { name: string }[]; note: string }[]; base: string | null }[] =
    [];
  const fetch: BoardFetch = (_url, init) => {
    const put = init.method === "PUT";
    if (put) sent.push(JSON.parse(init.body!) as (typeof sent)[number]);
    const body = put
      ? { rounds: [], updatedAt: `t${String(sent.length)}`, ...later }
      : { rounds: [], updatedAt: null, ...saved };
    return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
  };
  return { sent, server: { fetch, serverUrl: "https://x.test", token: "k" } };
}

function draw(s: ReturnType<typeof server>, more: Partial<LeagueSetup> = {}) {
  const storage = { getItem: () => null, setItem: () => undefined, removeItem: () => undefined };
  const byId = new Map([["sleeper:2", { playerId: "sleeper:2", tag: "target", note: "" }]]);
  const notes = { byId } as never;
  return render(
    <PlanView
      board={BOARD}
      setup={setup(more)}
      notes={notes}
      server={s.server}
      storage={storage}
    />,
  );
}

const add = async (name: string): Promise<void> => {
  const box = await screen.findByRole("searchbox", { name: /Add a player to Round 1,/ });
  fireEvent.input(box, { target: { value: name.slice(0, 3) } });
  fireEvent.click(screen.getByRole("button", { name: new RegExp(`^${name}`) }));
};

describe("the page", () => {
  it("adds, reorders, removes and notes, saving the whole plan each time", async () => {
    const s = server();
    draw(s);
    await add("Ann Early");
    await add("Cy Late");
    fireEvent.click(screen.getByRole("button", { name: "Move Cy Late up" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove Ann Early" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Note for Round 1, pick 5" }), {
      target: { value: "a back" },
    });
    await waitFor(() => expect(s.sent.at(-1)?.rounds[0]?.note).toBe("a back"));
    expect(s.sent.at(-1)?.rounds[0]?.players.map((p) => p.name)).toEqual(["Cy Late"]);
    expect(s.sent[0]?.base).toBeNull();
    expect(s.sent.at(-1)?.base).not.toBeNull();
  });

  it("offers your list for an empty round, and fills nothing in by itself", async () => {
    const s = server();
    draw(s);
    await screen.findByRole("searchbox", { name: /Round 1,/ });
    expect(screen.getAllByText("Who from your list usually lasts until here")[0]).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Remove/ })).toBeNull();
    expect(s.sent).toEqual([]);
  });

  it("says when a save went over another one", async () => {
    draw(server({}, { replaced: true }));
    await add("Ann Early");
    expect(await screen.findByText(REPLACED)).toBeTruthy();
  });

  it("says when the plan was made for another spot, and keeps it", async () => {
    const ann = { playerId: "sleeper:1", name: "Ann Early", position: "RB", team: "KC" };
    const rounds = [
      { round: 1, players: [ann], note: "" },
      { round: 2, players: [ann], note: "" },
    ];
    draw(server({ rounds, spot: 2, updatedAt: "t0" }));
    expect(await screen.findByText(/Made for spot 2, you now pick 5th/)).toBeTruthy();
    expect(screen.getByText(/also round 2/)).toBeTruthy();
  });

  it("changes nothing while the plan is unread", async () => {
    const fetch: BoardFetch = () =>
      Promise.resolve({ status: 500, json: () => Promise.resolve({}) });
    draw({ sent: [], server: { fetch, serverUrl: "https://x.test", token: "k" } });
    await waitFor(() => expect(screen.queryByText("Reading your plan…")).toBeNull());
    expect(screen.queryByRole("searchbox")).toBeNull();
  });

  it("points an auction to the price list", () => {
    draw(server(), { auction: true });
    expect(screen.getByRole("link", { name: "See the price list." })).toBeTruthy();
  });
});
