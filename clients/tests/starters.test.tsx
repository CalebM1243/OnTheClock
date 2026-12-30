import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, LineupPlayerOut, LineupSwapOut } from "../src/core/api.gen";
import { faceScore, setStarters, Starters, startersLine } from "../src/league/Starters";
import { WEEK_CSS } from "../src/league/week.styles";
import { PlayerMeta } from "../src/ui/PlayerMeta";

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

  /** Set lineup of A, B and C, with `n` of them to sit for someone better. */
  const changing = (n: number, more: Partial<LineupOut> = {}): LineupOut => {
    const set = ["A", "B", "C"].map((name) => ({ slot: "RB", player: player(name) }));
    const out = set.slice(0, n).map((seat) => swap(player(`New ${seat.player.name}`), seat.player));
    const best = set.map((seat, i) => ({ slot: seat.slot, player: out[i]?.start ?? seat.player }));
    return lineup({ best, changes: out, pointsSet: 128.1, ...more });
  };

  it("says all is set, with the best total, when nothing should change", () => {
    expect(startersLine(changing(0), true)).toBe("All set: 128.1 points");
  });

  it("says how many to change", () => {
    expect(startersLine(changing(1, { pointsSet: 120 }), true)).toBe(
      "1 to change. Best lineup: 128.1 points",
    );
    expect(startersLine(changing(2, { pointsSet: 110 }), true)).toBe(
      "2 to change. Best lineup: 128.1 points",
    );
  });

  it("counts an empty slot as one to change", () => {
    const holes = [{ slot: "RB", player: null, reason: "empty", fix: swap(player("A"), null) }];
    expect(startersLine(lineup({ holes }), true)).toBe("1 to change. Best lineup: 128.1 points");
  });

  it("names the best possible when a swap too small to advise is left", () => {
    expect(startersLine(changing(0, { pointsSet: 127.8 }), true)).toBe(
      "Lineup set. Best possible: 128.1 points",
    );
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
    render(<Starters lineup={lineup(more)} kept={false} onOpen={onOpen} />);
    return onOpen;
  };

  it("opens Lineup and says what it shows", () => {
    const onOpen = show();
    fireEvent.click(
      screen.getByRole("button", {
        name: "Your starters: Lineup set. Best possible: 128.1 points. Open Lineup",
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

describe("points under the faces on game day", () => {
  const starting = (more: Partial<LineupPlayerOut> = {}): LineupPlayerOut =>
    player("A", { kickoff: "2026-12-27T21:05:00Z", ...more });

  it("shows a projection, marked as one, before his game", () => {
    const found = faceScore(starting(), true);
    expect(found).toMatchObject({ points: 10, scored: false, live: false, tag: null });
    expect(found.when).toMatch(/^\w{3} \d{1,2}:\d\d$/);
  });

  it("says AM of a morning game, which would read as the evening without it", () => {
    const morning = new Date(2026, 11, 27, 8, 30).toISOString();
    expect(faceScore(starting({ kickoff: morning }), true).when).toMatch(/^\w{3} 8:30 AM$/);
  });

  it("shows real points and playing, then final", () => {
    expect(faceScore(playing("A"), true)).toMatchObject({
      points: 4,
      scored: true,
      when: "playing",
      live: true,
    });
    expect(faceScore(done("A"), true)).toMatchObject({ points: 12, when: "final", live: false });
  });

  it("says locked when his game has begun with no points in", () => {
    expect(faceScore(starting({ locked: true }), true)).toMatchObject({
      scored: false,
      when: "locked",
    });
  });

  it("shows an injury tag, not 0.0, for one ruled out who scored nothing", () => {
    for (const scored of [undefined, 0]) {
      const out = starting({ injury: "Out", ...(scored === undefined ? {} : { scored }) });
      expect(faceScore(out, true)).toMatchObject({ points: null, tag: "Out" });
    }
    expect(faceScore(starting({ injury: "Questionable" }), true).points).toBe(10);
  });

  it("says bye for one with no game", () => {
    const off = { ...player("A"), projected: 0, low: 0, high: 0 };
    expect(faceScore(off, true)).toMatchObject({ points: null, when: "bye" });
    // With points to come, it is only the schedule that is missing.
    expect(faceScore(player("A"), true)).toMatchObject({ points: 10, when: "" });
  });

  it("can't say who plays from an older read", () => {
    expect(faceScore(playing("A"), false)).toMatchObject({ when: "started", live: false });
  });

  it("says each number in words and leaves the card alone before the first kickoff", () => {
    const best = [playing("A"), starting()].map((p) => ({ slot: "RB", player: p }));
    render(<Starters lineup={lineup({ best })} kept={false} onOpen={() => undefined} />);
    const faces = [...document.querySelectorAll(".otl-face-pts")].map((f) => f.textContent);
    expect(faces).toEqual(["4.0 so far", "projected 10.0"]);
    cleanup();
    render(<Starters lineup={lineup({})} kept={false} onOpen={() => undefined} />);
    expect(document.querySelector(".otl-face-score")).toBeNull();
  });

  it("puts the last name under each face with points, a defense's club", () => {
    const best = [
      { slot: "WR", player: { ...playing("A"), name: "Amon-Ra St. Brown" } },
      { slot: "RB", player: { ...starting(), playerId: "B", name: "Bijan" } },
      {
        slot: "DEF",
        player: { ...playing("C"), name: "Seahawks D/ST", position: "DEF", team: "SEA" },
      },
    ];
    render(<Starters lineup={lineup({ best })} kept={false} onOpen={() => undefined} />);
    const names = [...document.querySelectorAll(".otl-face-name")];
    expect(names.map((one) => one.textContent)).toEqual(["St. Brown", "Bijan", "SEA"]);
    // The face's own button already says his whole name.
    expect(names.every((one) => one.getAttribute("aria-hidden") === "true")).toBe(true);
    const css = WEEK_CSS.match(/\.otl-face-name \{[^}]*\}/)?.[0] ?? "";
    expect(css).toContain("text-overflow: ellipsis");
  });

  it("draws no score under an empty slot", () => {
    const holes = [{ slot: "RB", player: null, reason: "empty", fix: swap(starting(), null) }];
    const best = [starting(), playing("B")].map((p) => ({ slot: "RB", player: p }));
    render(<Starters lineup={lineup({ holes, best })} kept={false} onOpen={() => undefined} />);
    expect(document.querySelectorAll(".otl-faces li")).toHaveLength(2);
    expect(document.querySelectorAll(".otl-face-score")).toHaveLength(1);
  });
});

describe("an IR tag beside words that say to IR", () => {
  afterEach(cleanup);
  const tag = (status: string, beside: string) =>
    render(<PlayerMeta player={{ injury: status }} beside={beside} />).container;

  it("is only read out", () => {
    const shown = tag("IR", "Move Ann to IR");
    expect(shown.querySelector(".op-injury")).toBeNull();
    expect(shown.querySelector(".ot-sr")?.textContent).toBe("on injured reserve");
  });

  it("stays for any other status, and beside other words", () => {
    expect(tag("Out", "Move Ann to IR").querySelector(".op-injury")).not.toBeNull();
    cleanup();
    expect(tag("IR", "Move Ann out of IR").querySelector(".op-injury")).not.toBeNull();
    cleanup();
    expect(tag("IR", "Drop Ann").querySelector(".op-injury")).not.toBeNull();
  });
});

describe("near the goal line (#2874)", () => {
  const drive = (redZone: boolean) => ({ redZone, asOf: new Date().toISOString() });

  it("marks who has the ball, in place of playing when near", () => {
    const best = [
      player("A", { ...playing("A"), drive: drive(true) }),
      player("B", { ...playing("B"), drive: drive(false) }),
      playing("C"),
    ].map((p) => ({ slot: "RB", player: p }));
    const view = render(
      <Starters lineup={lineup({ best })} kept={false} onOpen={() => undefined} />,
    );
    const faces = [...view.container.querySelectorAll(".otl-faces li")];
    expect(faces.map((f) => f.getAttribute("data-drive"))).toEqual(["near", "ball", null]);
    expect(faces[0]?.textContent).toContain("near the goal line");
    expect(faces[1]?.textContent).toContain("has the ball");
    expect(faces[1]?.textContent).not.toContain("goal line");
  });
});
