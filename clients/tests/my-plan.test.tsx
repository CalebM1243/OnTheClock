/** My plan on the Board (#2712). Every league and player is made up. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { BoardFetch } from "../src/board/load";
import {
  lastsUntil,
  leagueKey,
  likelyFor,
  planRows,
  rowTitle,
  spotWords,
  startRound,
} from "../src/board/plan/model";
import { DraftSpotContext } from "../src/board/DraftOrder";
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

  it("offer four at most, your list first, none twice and none gone well before", () => {
    const many = [1, 2, 3, 4, 5, 6, 7].map((n) => player(n, `P${String(n)}`));
    const likely = likelyFor(many, [many[0]!, many[5]!], 20, new Set([many[2]!.playerId]));
    expect(likely.map((l) => [l.player.name, l.listed])).toEqual([
      ["P6", true],
      ["P2", false],
      ["P4", false],
      ["P5", false],
    ]);
  });

  it("start at the round nearest his usual pick that has room", () => {
    const rows = planRows(setup());
    const full = [1, 2, 3, 4].map((n) => ({
      playerId: `sleeper:${String(n)}`,
      name: "x",
      position: "RB",
      team: "KC",
    }));
    expect(startRound(rows, [], 30, 12)).toBe(3);
    expect(startRound(rows, [{ round: 3, players: full, note: "" }], 30, 12)).toBe(2);
    expect(startRound(rows, [{ round: 1, players: full, note: "" }], null, 12)).toBe(2);
    expect(startRound(planRows(setup({ slot: 0 })), [], 30, 12)).toBe(3);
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

it("opens the draft spot where the page asks for it", async () => {
  const setSpot = vi.fn();
  render(
    <DraftSpotContext.Provider value={{ picks: null, setSpot } as never}>
      <PlanView
        board={BOARD}
        setup={setup({ slot: 0 })}
        notes={{ byId: new Map() } as never}
        server={server().server}
        storage={{ getItem: () => null, setItem: () => undefined }}
      />
    </DraftSpotContext.Provider>,
  );
  fireEvent.click(await screen.findByRole("button", { name: "Set your spot" }));
  expect(setSpot).toHaveBeenCalledOnce();
});

/** An empty round is one line until it is asked for. */
const unfold = async (): Promise<void> => {
  fireEvent.click(await screen.findByRole("button", { name: /^Round 1\b.*Add$/ }));
};

const search = async (): Promise<HTMLElement> => {
  const shut = screen.queryByRole("searchbox", { name: /Add a player to Round 1,/ });
  if (shut !== null) return shut;
  if (screen.queryByRole("button", { name: /to Round 1,|players for Round 1,/ }) === null)
    await unfold();
  fireEvent.click(
    await screen.findByRole("button", { name: /^(More players for|Add a player to) Round 1,/ }),
  );
  return screen.getByRole("searchbox", { name: /Add a player to Round 1,/ });
};

const add = async (name: string): Promise<void> => {
  const box = await search();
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
    fireEvent.click(screen.getByRole("button", { name: "Add a note to Round 1, pick 5" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Note for Round 1, pick 5" }), {
      target: { value: "a back" },
    });
    await waitFor(() => expect(s.sent.at(-1)?.rounds[0]?.note).toBe("a back"));
    expect(s.sent.at(-1)?.rounds[0]?.players.map((p) => p.name)).toEqual(["Cy Late"]);
    expect(s.sent[0]?.base).toBeNull();
    expect(s.sent.at(-1)?.base).not.toBeNull();
  });

  it("offers who is likely there, your list first, and fills nothing in by itself", async () => {
    const s = server();
    draw(s);
    await unfold();
    const chips = await screen.findByRole("list", { name: "Likely there in Round 1, pick 5" });
    const names = [...chips.querySelectorAll("button")].map((b) => b.getAttribute("aria-label"));
    expect(names).toEqual([
      "Add Bo Middle, RB, KC to Round 1, pick 5, on My list",
      "Add Ann Early, RB, KC to Round 1, pick 5",
      "Add Cy Late, RB, KC to Round 1, pick 5",
    ]);
    expect(screen.getByText(/^Pick 5, 20, 29, .*\. 0 of \d+ rounds planned\.$/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Remove/ })).toBeNull();
    expect(s.sent).toEqual([]);
  });

  it("adds a likely player in one press, offers him nowhere else, and keeps the focus", async () => {
    const s = server();
    draw(s);
    await unfold();
    fireEvent.click(await screen.findByRole("button", { name: /^Add Bo Middle.*to Round 1,/ }));
    await waitFor(() => expect(s.sent).toHaveLength(1));
    expect(screen.queryByRole("button", { name: /^Add Bo Middle/ })).toBeNull();
    const round = screen.getByRole("listitem", { name: "Round 1, pick 5" });
    await waitFor(() => expect(round.contains(document.activeElement)).toBe(true));
    fireEvent.click(screen.getByRole("button", { name: "Remove Bo Middle" }));
    await waitFor(() => expect(round.contains(document.activeElement)).toBe(true));
  });

  it("walks the search results with the arrow keys", async () => {
    draw(server());
    const box = await search();
    fireEvent.input(box, { target: { value: "a" + "n" } });
    box.focus();
    fireEvent.keyDown(box, { key: "ArrowDown" });
    expect(document.activeElement?.textContent).toContain("Ann Early");
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(document.activeElement).toBe(box);
  });

  it("offers no one without a spot", async () => {
    draw(server(), { slot: 0 });
    await unfold();
    await screen.findByRole("button", { name: "Add a player to Round 1" });
    expect(screen.queryByRole("list", { name: /^Likely there/ })).toBeNull();
    expect(screen.getByText(/pick numbers show here once your draft spot is set/)).toBeTruthy();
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
    expect(screen.queryByRole("button", { name: /Search players/ })).toBeNull();
  });

  it("plans an auction by roster spot, not by round", async () => {
    draw(server(), { auction: true });
    expect(await screen.findByRole("group", { name: "Start the plan from" })).toBeTruthy();
    expect(screen.queryByText("Round 1")).toBeNull();
  });
});
