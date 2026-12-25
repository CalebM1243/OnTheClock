import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, LineupPlayerOut, LineupSwapOut } from "../src/core/api.gen";
import { setStarters, Starters, startersLine } from "../src/league/Starters";

afterEach(cleanup);

function player(name: string, more: Partial<LineupPlayerOut> = {}): LineupPlayerOut {
  return {
    playerId: name,
    name,
    position: "RB",
    team: "KC",
    injury: null,
    projected: 10,
    low: 3,
    high: 18,
    locked: false,
    rain: false,
    counted: null,
    ...more,
  };
}

const playing = (name: string): LineupPlayerOut =>
  player(name, { scored: 4, low: 6, high: 14, locked: true });
const done = (name: string): LineupPlayerOut =>
  player(name, { scored: 12, low: 12, high: 12, locked: true });

function swap(start: LineupPlayerOut, sit: LineupPlayerOut | null): LineupSwapOut {
  return { start, sit, pointsChange: 3, oddsChange: null, moves: [] };
}

function lineup(more: Partial<LineupOut>): LineupOut {
  return {
    week: 16,
    team: "Little Lambs",
    opponent: "Rams",
    noOdds: null,
    notes: [],
    startersKnown: true,
    fine: false,
    oddsSet: 0.6,
    oddsBest: 0.7,
    oddsIfTheyFix: null,
    pointsSet: 96.4,
    pointsBest: 128.13,
    weeklySource: "sleeper",
    opponentPoints: 100,
    holes: [],
    changes: [],
    upside: null,
    closeCalls: [],
    best: ["A", "B", "C"].map((name) => ({ slot: "RB", player: player(name) })),
    projectionsAt: null,
    rainPending: false,
    ...more,
  };
}

const named = (found: ReturnType<typeof setStarters>): string[] =>
  found.map((s) => `${s.player?.name ?? "empty"}${s.change ? "*" : ""}`);

describe("the set lineup", () => {
  it("is the best one with each change undone", () => {
    const changes = [swap(player("B"), player("Bench"))];
    expect(named(setStarters(lineup({ changes })))).toEqual(["A", "Bench*", "C"]);
  });

  it("leaves out a defender we don't rate, in the faces and in the counts", () => {
    const defender = player("Defender", { position: null, team: null });
    const found = lineup({
      best: [
        { slot: "RB", player: done("A") },
        { slot: "LB", player: defender },
        { slot: "DL", player: { ...defender, scored: 3, low: 3, high: 3 } },
      ],
    });
    expect(named(setStarters(found))).toEqual(["A"]);
    expect(startersLine(found, true)).toBe("1 done");
  });

  it("is what the server says is set, also when the better swap is too small to advise", () => {
    const setSeats = ["A", "Set", "C"].map((name) => ({ slot: "RB", player: player(name) }));
    expect(named(setStarters(lineup({ fine: true, setSeats })))).toEqual(["A", "Set", "C"]);
    const changes = [swap(player("B"), player("Set"))];
    expect(named(setStarters(lineup({ changes, setSeats })))).toEqual(["A", "Set*", "C"]);
  });

  it("marks an empty slot and a player who can't score, and leaves out defender seats", () => {
    const resting = player("Resting");
    const setSeats = [
      { slot: "RB", player: null },
      { slot: "TE", player: resting },
      { slot: "LB", player: player("Defender", { position: null, team: null }) },
      { slot: "WR", player: player("A") },
    ];
    const holes = [
      { slot: "RB", player: null, reason: "empty", fix: null },
      { slot: "TE", player: resting, reason: "bye", fix: null },
    ];
    expect(named(setStarters(lineup({ holes, setSeats })))).toEqual(["empty*", "Resting*", "A"]);
  });

  it("has an empty slot where a fix fills one", () => {
    const holes = [{ slot: "RB", player: null, reason: "empty", fix: swap(player("A"), null) }];
    expect(named(setStarters(lineup({ holes })))).toEqual(["empty*", "B", "C"]);
  });

  it("keeps a player on a bye whom nobody can replace, marked", () => {
    const holes = [{ slot: "TE", player: player("Resting"), reason: "bye", fix: null }];
    const best = [
      { slot: "RB", player: player("A") },
      { slot: "TE", player: null },
      { slot: "DL", player: null },
    ];
    expect(named(setStarters(lineup({ holes, best })))).toEqual(["A", "Resting*"]);
  });

  it("shows fourteen starters", () => {
    const best = Array.from({ length: 14 }, (_, i) => ({ slot: "WR", player: player(`P${i}`) }));
    expect(setStarters(lineup({ best }))).toHaveLength(14);
  });
});

describe("the line under the faces", () => {
  const stages = (...players: LineupPlayerOut[]): LineupOut =>
    lineup({ best: players.map((p) => ({ slot: "RB", player: p })) });

  it("says how many are set and the best total before any game", () => {
    expect(startersLine(lineup({}), true)).toBe("3 set, best lineup 128.1");
  });

  it("does not count an empty slot as set", () => {
    const holes = [{ slot: "RB", player: null, reason: "empty", fix: swap(player("A"), null) }];
    expect(startersLine(lineup({ holes }), true)).toBe("2 set, best lineup 128.1");
  });

  it("counts playing, done and to come during games", () => {
    const now = stages(playing("A"), done("B"), player("C"));
    expect(startersLine(now, true)).toBe("1 playing, 1 done, 1 to come");
  });

  it("says done alone when all are", () => {
    expect(startersLine(stages(done("A"), done("B")), true)).toBe("2 done");
  });

  it("says started when an older read can't say who plays", () => {
    expect(startersLine(stages(playing("A"), player("B")), false)).toBe("1 started, 1 to come");
  });

  it("says started when a game has begun with no points in", () => {
    const now = stages(player("A", { locked: true }), player("B"));
    expect(startersLine(now, true)).toBe("1 started, 1 to come");
  });

  it("claims nothing as set when the set lineup couldn't be read", () => {
    expect(startersLine(lineup({ startersKnown: false }), true)).toBe("Best lineup 128.1");
  });
});

describe("the card", () => {
  const show = (more: Partial<LineupOut> = {}) => {
    const onOpen = vi.fn();
    render(<Starters lineup={lineup(more)} onOpen={onOpen} />);
    return onOpen;
  };

  it("opens Lineup and says what it shows", () => {
    const onOpen = show();
    fireEvent.click(
      screen.getByRole("button", {
        name: "Your starters: 3 set, best lineup 128.1. Open Lineup",
      }),
    );
    expect(onOpen).toHaveBeenCalledOnce();
  });

  it("names each face and rings the one to change", () => {
    show({ changes: [swap(player("B"), player("Bench"))] });
    const faces = [...document.querySelectorAll(".otl-faces li")];
    expect(faces.map((f) => f.textContent?.replace("RB", "").trim())).toEqual([
      "A",
      "Bench, to change",
      "C",
    ]);
    expect(faces.map((f) => f.getAttribute("data-change"))).toEqual(["false", "true", "false"]);
  });

  it("draws an empty slot as a dashed circle and says so", () => {
    show({ holes: [{ slot: "RB", player: null, reason: "empty", fix: swap(player("A"), null) }] });
    expect(document.querySelector(".otl-faces .otl-nobody")).not.toBeNull();
    screen.getByText("Empty slot");
  });

  it("is called the best lineup when the set one couldn't be read", () => {
    show({ startersKnown: false });
    screen.getByRole("heading", { name: "Best lineup" });
  });

  it("counts an older read's games as started, not as playing", () => {
    const live = {
      asOf: null,
      ended: false,
      known: true,
      left: 3,
      opponentLeft: 1,
      opponentPoints: 1,
      points: 4,
      rough: true,
      unscored: true,
    };
    const best = [playing("A"), player("B")].map((p) => ({ slot: "RB", player: p }));
    show({ live, best });
    screen.getByText("1 started, 1 to come");
  });
});
