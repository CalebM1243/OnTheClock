/** One tap fills My plan (#3151). Every league and player is made up. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { BoardFetch } from "../src/board/load";
import { FirstRounds } from "../src/league/FirstRounds";
import { Finished } from "../src/practice/Finished";
import { FillButton, otherSpot } from "../src/board/plan/FillButton";
import {
  fillPlan,
  fromPast,
  fromPicks,
  fromRows,
  joinedWords,
  joinFound,
  type Found,
} from "../src/board/plan/fill";
import { loadPlan } from "../src/board/plan/load";
import { PlanView } from "../src/board/plan/PlanView";
import type { BoardOut, PlanPlayer, PlanRound } from "../src/core/api.gen";
import { PAST_KEY } from "../src/practice/past-list";
import { DEFAULT_SETUP, type LeagueSetup } from "../src/site/league-setup";

afterEach(cleanup);

const man = (n: number): PlanPlayer => ({
  playerId: `sleeper:${String(n)}`,
  name: `Player ${String(n)}`,
  position: "RB",
  team: "KC",
});
const round = (n: number, ids: number[], note = ""): PlanRound => ({
  round: n,
  players: ids.map(man),
  note,
});
const found = (n: number, ids: number[]): Found => ({ round: n, players: ids.map(man) });
const names = (rounds: readonly PlanRound[]) =>
  rounds.map((r) => [r.round, ...(r.players ?? []).map((p) => p.playerId.slice(8))]);

describe("joining what was found to the plan", () => {
  it("fills an empty plan", () => {
    const got = joinFound([], [found(1, [1, 2, 3]), found(2, [4])], 15);
    expect(names(got.rounds)).toEqual([
      [1, "1", "2", "3"],
      [2, "4"],
    ]);
    expect(joinedWords(got)).toBe("Added 4 players to 2 rounds.");
  });

  it("puts new names behind mine, up to four, none twice, and keeps the note", () => {
    const got = joinFound([round(1, [9, 2, 8], "a back")], [found(1, [1, 2, 3])], 15);
    expect(names(got.rounds)).toEqual([[1, "9", "2", "8", "1"]]);
    expect(got.rounds[0]?.note).toBe("a back");
    expect(joinedWords(got)).toBe("Added 1 player to 1 round. 1 round was full.");
  });

  it("changes nothing in a full round", () => {
    const got = joinFound(
      [round(1, [1, 2, 3, 4]), round(2, [5, 6, 7, 8])],
      [found(1, [9]), found(2, [5, 10])],
      15,
    );
    expect(got.added).toBe(0);
    expect(joinedWords(got)).toBe("Nothing new to add. 2 rounds were full.");
  });

  it("says so when the plan has them all", () => {
    const got = joinFound([round(1, [1])], [found(1, [1])], 15);
    expect(joinedWords(got)).toBe("Nothing new to add. Your plan has these already.");
  });

  it("allows a player who is in another round, and drops rounds past the league's", () => {
    const got = joinFound([round(1, [1])], [found(2, [1]), found(16, [2])], 15);
    expect(names(got.rounds)).toEqual([
      [1, "1"],
      [2, "1"],
    ]);
  });

  it("takes the three of each round, a pressed name first", () => {
    const took = (id: string) => ({
      pickNo: 1,
      round: 1,
      playerId: id,
      name: `P${id}`,
      position: "RB",
      nflTeam: "KC",
    });
    const rows = [
      { round: 1, of: 40, top: [1, 2].map((n) => ({ player: took(String(n)), times: n })) },
    ];
    const got = fromRows(rows, [{ round: 1, playerId: "2" }]);
    expect(got[0]?.players.map((p) => p.playerId)).toEqual(["sleeper:2", "sleeper:1"]);
  });

  it("takes each round's pick of a practice draft, a kept player's too", () => {
    const pick = (r: number, id: string | null) => ({
      round: r,
      playerId: id,
      name: "x",
      position: "RB",
    });
    const got = fromPicks([pick(1, "sleeper:1"), pick(2, null), pick(3, "sleeper:3")]);
    expect(got.map((f) => f.round)).toEqual([1, 3]);
    const past = fromPast({
      team: [{ playerId: "sleeper:7", name: "x", position: "WR", nflTeam: null, at: "4.07" }],
    } as never);
    expect(past[0]?.round).toBe(4);
  });

  it("names another spot", () => {
    expect(otherSpot(9, 3)).toBe("This was drafted from spot 9. You pick 3rd.");
    expect(otherSpot(3, 3)).toBeNull();
    expect(otherSpot(9, 0)).toBeNull();
  });
});

interface Sent {
  rounds: PlanRound[];
  base: string | null;
  spot?: number | null;
}

function server(saved: PlanRound[] = [], fail: "read" | "save" | null = null) {
  const sent: Sent[] = [];
  let held = saved;
  const fetch: BoardFetch = (_url, init) => {
    const put = init.method === "PUT";
    if (fail === (put ? "save" : "read"))
      return Promise.resolve({ status: 500, json: () => Promise.resolve({}) });
    if (put) {
      const body = JSON.parse(init.body!) as Sent;
      sent.push(body);
      held = body.rounds;
    }
    const body = { rounds: held, updatedAt: `t${String(sent.length)}` };
    return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
  };
  return { sent, server: { fetch, serverUrl: "https://x.test", token: "k" } };
}

const fill = { league: "sleeper:1", found: [found(1, [1])], count: 15, spot: 3 };

describe("saving it", () => {
  it("reads first, saves once over what it read, and can take it back", async () => {
    const s = server([round(2, [2])]);
    const done = await fillPlan(s.server, fill);
    expect(s.sent).toHaveLength(1);
    expect(s.sent[0]).toMatchObject({ base: "t0", spot: 3 });
    expect(names(s.sent[0]!.rounds)).toEqual([
      [1, "1"],
      [2, "2"],
    ]);
    expect(done.ok && (await done.undo())).toBe("Undone.");
    expect(names(s.sent[1]!.rounds)).toEqual([[2, "2"]]);
    expect(s.sent[1]?.base).toBe("t1");
  });

  it("never saves over a plan it couldn't read", async () => {
    const s = server([], "read");
    const done = await fillPlan(s.server, fill);
    expect(done.ok).toBe(false);
    expect(s.sent).toEqual([]);
  });

  it("says when the save is refused", async () => {
    const done = await fillPlan(server([], "save").server, fill);
    expect(!done.ok && done.message).toMatch(/^Not saved\./);
  });

  it("says what was added, with Undo", async () => {
    const s = server();
    render(<FillButton server={s.server} label="Use as my plan" fill={() => fill} />);
    fireEvent.click(screen.getByRole("button", { name: "Use as my plan" }));
    expect(await screen.findByText(/Added 1 player to 1 round/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(await screen.findByText(/Undone/)).toBeTruthy();
    expect(s.sent.at(-1)?.rounds).toEqual([]);
  });
});

describe("under a result", () => {
  const client = (s: ReturnType<typeof server>) => ({
    fetch: ((url: string, init: Parameters<BoardFetch>[1]) => {
      if (url.includes("/plans/")) return s.server.fetch(url, init);
      const took = { pickNo: 3, round: 1, playerId: "1", name: "Ann Early", position: "RB" };
      const body = url.endsWith("/first-rounds")
        ? {
            state: "done",
            done: 1,
            total: 1,
            rounds: 1,
            runs: [{ picks: [{ ...took, nflTeam: "KC" }] }],
          }
        : [];
      return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
    }) as BoardFetch,
    baseUrl: "https://x.test",
    token: "k",
  });

  it("uses the first rounds of an ESPN league as the plan", async () => {
    const s = server();
    const asked = { platform: "espn" as const, leagueId: "7", user: "", spot: 3, teams: 12 };
    render(<FirstRounds client={client(s) as never} asked={asked} />);
    fireEvent.click(screen.getByRole("button", { name: "Play it out" }));
    fireEvent.click(await screen.findByRole("button", { name: "Use as my plan" }));
    await waitFor(() => expect(s.sent).toHaveLength(1));
    expect(names(s.sent[0]!.rounds)).toEqual([[1, "1"]]);
  });

  const end = (s: ReturnType<typeof server>, settings: object, auction: unknown = null) =>
    render(
      <Finished
        api={client(s) as never}
        draftId="practice-x"
        teams={12}
        auction={auction as never}
        mine={[{ pickNo: 3, round: 1, playerId: "sleeper:1", name: "Ann Early" } as never]}
        result={null}
        noReport
        past={[]}
        settings={settings as never}
        onStarted={() => undefined}
        storage={{ getItem: () => null, setItem: () => undefined }}
      />,
    );

  it("uses a practice draft's picks as the plan of its Sleeper league", async () => {
    const s = server();
    end(s, { sleeperLeague: "5", slot: 3 });
    fireEvent.click(screen.getByRole("button", { name: "Use these picks as my plan" }));
    await waitFor(() => expect(s.sent).toHaveLength(1));
    expect(names(s.sent[0]!.rounds)).toEqual([[1, "1"]]);
  });

  it("leaves the button out of a draft with no league", () => {
    end(server(), { slot: 3 });
    expect(screen.queryByRole("button", { name: "Use these picks as my plan" })).toBeNull();
  });
});

const past = {
  draftId: `practice-${"a".repeat(32)}`,
  at: 1,
  kind: "espn:7",
  label: "12 teams · ESPN league",
  teams: 12,
  auction: false,
  slot: 9,
  grade: "A",
  rank: 1,
  playoffs: 0.5,
  team: [{ playerId: "sleeper:1", name: "Ann Early", position: "RB", nflTeam: "KC", at: "1.09" }],
};

function view(s: ReturnType<typeof server>, more: Partial<LeagueSetup>, kept: unknown[] = []) {
  const storage = {
    getItem: (key: string) => (key === PAST_KEY ? JSON.stringify(kept) : null),
    setItem: () => undefined,
    removeItem: () => undefined,
  };
  render(
    <PlanView
      board={{ players: [] } as unknown as BoardOut}
      setup={{ ...DEFAULT_SETUP, teams: 12, slot: 3, ...more }}
      notes={{ byId: new Map() } as never}
      server={s.server}
      storage={storage}
    />,
  );
}

describe("an empty plan", () => {
  it("starts from the last practice draft of the league, saying it was another spot", async () => {
    const s = server();
    view(s, { source: { kind: "espn", id: "7" } }, [past]);
    const button = await screen.findByRole("button", {
      name: "Start from my last practice draft (A, spot 9)",
    });
    expect(screen.getByText("This was drafted from spot 9. You pick 3rd.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Start from my first six rounds" })).toBeTruthy();
    expect(screen.queryByRole("listitem")).toBeNull();
    fireEvent.click(button);
    await waitFor(() => expect(s.sent).toHaveLength(1));
    expect(await screen.findByText(/Added 1 player to 1 round/)).toBeTruthy();
    expect(await screen.findByRole("button", { name: "Undo" })).toBeTruthy();
    expect(await screen.findByRole("button", { name: /^Round 2\b.*Add$/ })).toBeTruthy();
  });

  it("can be filled by hand instead", async () => {
    view(server(), { source: { kind: "sleeper", id: "5" } });
    fireEvent.click(await screen.findByRole("button", { name: "Fill it in myself" }));
    expect(screen.getByRole("button", { name: /^Round 1\b.*Add$/ })).toBeTruthy();
  });

  it("offers no start without a league", async () => {
    view(server(), {}, [past]);
    expect(await screen.findByRole("button", { name: /^Round 1\b.*Add$/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Start from/ })).toBeNull();
  });
});

describe("players as a practice answer names them (#3216)", () => {
  const row = (round: number, playerId: string) => ({
    round,
    of: 40,
    top: [
      {
        player: {
          pickNo: 1,
          round,
          playerId,
          name: `P${playerId}`,
          position: "RB",
          nflTeam: "KC",
        },
        times: 1,
      },
    ],
  });
  const pick = (round: number, playerId: string) => ({
    round,
    playerId,
    name: `P${playerId}`,
    position: "RB",
  });

  it("writes the Board's key: a Sleeper id, a defense and an ESPN player", () => {
    const got = fromPicks([pick(1, "9048"), pick(2, "BAL"), pick(3, "espn:4040")]);
    expect(got.flatMap((f) => f.players.map((p) => p.playerId))).toEqual([
      "sleeper:9048",
      "sleeper:BAL",
      "espn:4040",
    ]);
  });

  it("gives nobody twice after the first rounds and a practice draft", () => {
    const rounds = joinFound([], fromRows([row(1, "9048")], []), 15).rounds;
    expect(joinFound(rounds, fromPicks([pick(1, "9048")]), 15).added).toBe(0);
  });

  it("mends a saved plan with bare ids, one of each in a round", async () => {
    const bare = { playerId: "9048", name: "Yale Birch", position: "WR", team: null };
    const keyed = { ...bare, playerId: "sleeper:9048", team: "KC" };
    const s = server([{ round: 3, players: [bare, keyed], note: "" }]);
    const got = await loadPlan(s.server, "sleeper:1");
    expect(got.kind === "ok" && got.value.rounds).toEqual([
      { round: 3, players: [keyed], note: "" },
    ]);
  });
});

describe("an empty plan with no draft spot", () => {
  it("asks for the spot there, then offers the first rounds", async () => {
    view(server(), { source: { kind: "sleeper", id: "5" }, slot: 0 });
    const spot = await screen.findByLabelText("Your draft spot");
    expect(screen.queryByRole("button", { name: "Start from my first six rounds" })).toBeNull();
    fireEvent.change(spot, { target: { value: "4" } });
    expect(screen.getByRole("button", { name: "Start from my first six rounds" })).toBeTruthy();
  });
});
